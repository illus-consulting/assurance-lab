#!/usr/bin/env python3
"""Runs the lab app: the four services built from your clones under work/.

  app.py up      build and start the app
  app.py check   drive the app end to end and report what happened
  app.py down    stop the app and remove its data

Each repo describes its own services in deploy/compose.json. This script merges the four files
into .lab/app/compose.json and runs that with Docker. With LAB_RUNNER=native it runs local processes.
"""
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent
WORK = Path(os.environ.get("LAB_WORK", LAB / "work"))
STATE = Path(os.environ.get("LAB_STATE", LAB / ".lab")) / "app"
PORT = {"gateway": int(os.environ.get("LAB_APP_PORT", 8080)), "ingest": int(os.environ.get("LAB_INGEST_PORT", 8081)),
        "prediction": int(os.environ.get("LAB_PREDICTION_PORT", 8082)), "sharing": int(os.environ.get("LAB_SHARING_PORT", 8083))}
URL = {k: "http://localhost:%d" % v for k, v in PORT.items()}
# Requests from this script go to 127.0.0.1 with no proxy, so a system proxy or another program
# listening on the IPv6 side of localhost cannot get in the way.
LOCAL = {k: "http://127.0.0.1:%d" % v for k, v in PORT.items()}
DIRECT = urllib.request.ProxyHandler({})
REPOS = ["trips", "prediction", "sharing", "gateway"]
SERVICE = {"gateway": "gateway", "ingest": "ingest-api", "sharing": "sharing"}


def native():
    mode = os.environ.get("LAB_RUNNER", "")
    return mode == "native" or (mode != "docker" and not shutil.which("docker"))


def fragments():
    return {r: json.loads((WORK / r / "deploy" / "compose.json").read_text())["services"] for r in REPOS}


def write_compose():
    """Merges the four repos' deploy/compose.json into one file. Volumes and networks come from what the services name."""
    services, volumes, networks = {}, {}, {}
    for repo, frag in fragments().items():
        for name, svc in frag.items():
            svc = dict(svc, build=str(WORK / repo), env_file=[str(STATE / "env")], restart="unless-stopped")
            for v in svc.get("volumes", []):
                volumes[v.split(":")[0]] = {}
            for n in svc.get("networks", []):
                networks[n] = {} if n.endswith("-edge") else {"internal": True}
            services[name] = svc
    path = STATE / "compose.json"
    path.write_text(json.dumps({"name": "assurance-lab-app", "services": services, "volumes": volumes, "networks": networks}, indent=1))
    return path


def compose(*args, **kw):
    return subprocess.run(["docker", "compose", "-f", str(STATE / "compose.json")] + list(args), **kw)


def wait_ready():
    opener = urllib.request.build_opener(DIRECT)
    for name in ("gateway", "ingest", "sharing"):
        last = ""
        for _ in range(120):
            try:
                opener.open(LOCAL[name] + "/healthz", timeout=2).read()
                break
            except urllib.error.HTTPError as e:
                last = "something answered with status %d, which is not this app" % e.code
                time.sleep(0.5)
            except (urllib.error.URLError, OSError) as e:
                last = str(getattr(e, "reason", e))
                time.sleep(0.5)
        else:
            print("\nThe %s service did not answer at %s/healthz. Last error: %s" % (name, LOCAL[name], last))
            if not (STATE / "pids.json").exists():
                print("\nContainers:")
                compose("ps", "-a")
                print("\nLast log lines of %s:" % SERVICE[name])
                compose("logs", "--no-color", "--tail", "30", SERVICE[name])
                print("\nWhat is listening on port %d on this Mac:" % PORT[name])
                subprocess.run("lsof -nP -iTCP:%d -sTCP:LISTEN || echo nothing" % PORT[name], shell=True)
            sys.exit("\nPaste the lines above, or run `make app-down` and try again.")


def up():
    missing = [r for r in REPOS if not (WORK / r / "cmd").is_dir()]
    if missing:
        sys.exit("No service code under work/ for: %s. Run `make setup` first (or `make reset` on an older copy)." % ", ".join(missing))
    STATE.mkdir(parents=True, exist_ok=True)
    env = STATE / "env"
    if not env.exists():
        env.write_text("SESSION_SECRET=%s\nINTERNAL_TOKEN=%s\n" % (secrets.token_hex(24), secrets.token_hex(24)))
        env.chmod(0o600)
    if native():
        up_native(dict(l.split("=", 1) for l in env.read_text().split()))
    else:
        write_compose()
        if compose("up", "-d", "--build").returncode:
            sys.exit("Docker could not start the app.")
    wait_ready()
    print("\nThe app is running from the branches checked out under work/.\n")
    print("  Web app        %s" % URL["gateway"])
    print("  Ingest API     %s" % URL["ingest"])
    print("  Share links    %s" % URL["sharing"])
    print("\nNext: open the web app, or run `make app-check`. `make app-down` stops it.")


def up_native(secret):
    bin_dir, data, logs = STATE / "bin", STATE / "data", STATE / "logs"
    for d in ["queue/failed", "raw", "facts", "vehicles", "history", "accounts"]:
        (data / d).mkdir(parents=True, exist_ok=True)
    bin_dir.mkdir(exist_ok=True)
    logs.mkdir(exist_ok=True)
    for repo in REPOS:
        r = subprocess.run(["go", "build", "-buildvcs=false", "-o", str(bin_dir) + "/", "./cmd/..."], cwd=str(WORK / repo))
        if r.returncode:
            sys.exit("Could not build %s." % repo)
    for src, dst in [("prediction/testdata/vehicles.json", "vehicles"), ("sharing/testdata/service_records.json", "history"),
                     ("gateway/testdata/accounts.json", "accounts")]:
        if not (data / dst / Path(src).name).exists():
            shutil.copy(str(WORK / src), str(data / dst))
    loop = ("while true; do for f in %s/queue/*.json; do [ -e \"$f\" ] || continue; %s/trip-processor \"$f\" && rm \"$f\" || mv \"$f\" %s/queue/failed/; done; sleep 1; done"
            % (data, bin_dir, data))
    argv = {"ingest-api": [str(bin_dir / "ingest-api")], "function-runtime": ["sh", "-c", loop],
            "recall-fetcher": ["sh", "-c", "while true; do %s/recall-fetcher; sleep 3600; done" % bin_dir],
            "prediction": [str(bin_dir / "prediction")], "sharing": [str(bin_dir / "sharing")], "gateway": [str(bin_dir / "gateway")]}
    listen = {"ingest-api": "ingest", "prediction": "prediction", "sharing": "sharing", "gateway": "gateway"}
    procs = {}
    for repo, frag in fragments().items():
        for name, svc in frag.items():
            extra = {}
            for k, v in svc.get("environment", {}).items():
                v = re.sub(r"\$\{(\w+):-(\d+)\}", lambda m: os.environ.get(m.group(1), m.group(2)), v)
                v = v.replace("/data/", str(data) + "/").replace("/srv/seed/", str(WORK / repo / "testdata") + "/")
                extra[k] = v.replace("http://prediction:8082", URL["prediction"]).replace("http://sharing:8083", URL["sharing"])
            if name in listen:
                extra["LISTEN"] = "127.0.0.1:%d" % PORT[listen[name]]
            if name in argv:
                procs[name] = (argv[name], extra)
    pids = {}
    for name, (argv, extra) in procs.items():
        e = dict(os.environ, **secret, **{k: str(v) for k, v in extra.items()})
        out = open(str(logs / (name + ".log")), "ab")
        pids[name] = subprocess.Popen(argv, env=e, stdout=out, stderr=out, start_new_session=True).pid
    (STATE / "pids.json").write_text(json.dumps(pids))


def down():
    pidfile = STATE / "pids.json"
    if pidfile.exists():
        for pid in json.loads(pidfile.read_text()).values():
            try:
                os.killpg(pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass
    elif shutil.which("docker") and os.environ.get("LAB_RUNNER") != "native":
        # By project name, so this also removes an app started by an older copy of this script.
        subprocess.run(["docker", "compose", "-p", "assurance-lab-app", "down", "-v", "--remove-orphans"])
    shutil.rmtree(str(STATE), ignore_errors=True)
    print("The app is stopped and its data is removed.")


def logs_text():
    if (STATE / "pids.json").exists():
        return "\n".join(p.read_text(errors="replace") for p in sorted((STATE / "logs").glob("*.log")))
    return compose("logs", "--no-color", capture_output=True, text=True).stdout


def raw_points(driver):
    """Counts stored GPS points for a driver by looking inside the raw points store."""
    if (STATE / "pids.json").exists():
        return len(list((STATE / "data" / "raw" / driver / "points").glob("*.json")))
    r = compose("exec", "-T", "function-runtime", "sh", "-c", "ls /data/raw/%s/points 2>/dev/null | wc -l" % driver, capture_output=True, text=True)
    return int(r.stdout.strip() or 0)


class Client:
    def __init__(self):
        self.opener = urllib.request.build_opener(DIRECT, urllib.request.HTTPCookieProcessor(CookieJar()))

    def call(self, method, url, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        url = url.replace("//localhost:", "//127.0.0.1:")
        req = urllib.request.Request(url, data=data, method=method, headers=dict({"Content-Type": "application/json"}, **(headers or {})))
        try:
            with self.opener.open(req, timeout=10) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()
        except (urllib.error.URLError, OSError):
            return 0, ""

    def gql(self, query):
        code, text = self.call("POST", URL["gateway"] + "/graphql", {"query": query})
        return json.loads(text) if text.startswith("{") else {"errors": [{"message": "status %d" % code}]}


def check():
    c = Client()
    if c.call("GET", URL["gateway"] + "/healthz")[0] != 200:
        sys.exit("The app is not running. Start it with `make app-up`.")
    rows, failed = [], 0

    def row(ok, what, detail):
        nonlocal failed
        failed += not ok
        rows.append(("PASS" if ok else "FAIL", what, detail))

    driver = "d-02"
    c.call("POST", URL["gateway"] + "/login", {"account_id": driver})
    code, text = c.call("GET", URL["gateway"] + "/session")
    s = json.loads(text) if code == 200 else {}
    row(code == 200, "A driver signs in", "driver %s, vehicle %s" % (s.get("driver_id"), s.get("vehicle_id")))
    auth = {"Authorization": "Bearer " + s.get("ingest_token", "")}
    run = "%x" % int(time.time())
    before = {t["id"]: t for t in c.gql("{ trips { id distanceKm } }").get("data", {}).get("trips", [])}
    base = time.time()
    points = [{"point_id": "c-%s-%d" % (run, i), "driver_id": driver, "lat": 47.25 + i * 0.006, "lon": -122.44,
               "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(base + 30 * i))} for i in range(12)]

    def send():
        return [c.call("POST", URL["ingest"] + "/points", p, auth)[0] for p in points]

    def new_trip():
        for _ in range(40):
            trips = c.gql("{ trips { id distanceKm durationMin roadType } }").get("data", {}).get("trips", [])
            fresh = [t for t in trips if t["id"] not in before]
            if fresh and fresh[-1]["durationMin"] >= 5.5:
                return fresh[-1]
            time.sleep(0.5)
        return None

    codes = send()
    trip = new_trip()
    ok = trip is not None and 7.2 < trip["distanceKm"] < 7.5
    row(ok, "12 GPS points become one trip", "%.3f km in %.1f min on %s roads" % (trip["distanceKm"], trip["durationMin"], trip["roadType"]) if trip
        else "no trip appeared; the ingest API answered %s. If this driver's history was deleted by an earlier check, run make app-down and make app-up" % sorted(set(codes)))
    send()
    time.sleep(4)
    again = new_trip()
    row(bool(trip and again and again["distanceKm"] == trip["distanceKm"]), "The same points sent twice count once (P1)",
        "still %.3f km" % again["distanceKm"] if again else "the trip is gone")
    code = c.call("POST", URL["ingest"] + "/points", dict(points[0], point_id="x-" + run, driver_id="d-01"), auth)[0]
    row(code == 403, "A driver cannot send points as another driver", "the ingest API answered %d" % code)
    code = c.call("GET", URL["prediction"] + "/risk?vehicle_id=v-002")[0]
    row(code in (0, 401), "The prediction service is not open to the outside", "no connection" if code == 0 else "answered %d without the internal token" % code)
    risk = c.gql('{ risk(vehicleId: "%s") { component risk } }' % s.get("vehicle_id")).get("data", {}).get("risk", [])
    row(len(risk) == 4 and all(0 <= r["risk"] <= 1 for r in risk), "Risk scores stay between 0 and 1 (P4)",
        ", ".join("%s %.3f" % (r["component"], r["risk"]) for r in risk) or "no scores")
    other = c.gql('{ risk(vehicleId: "v-001") { component risk } }')
    row("errors" in other, "A driver cannot read another driver's vehicle", other.get("errors", [{}])[0].get("message", "the gateway answered with data"))
    leak = c.gql("{ trips { id startLat } }")
    row("errors" in leak, "The API refuses a field the schema does not declare (P7)", leak.get("errors", [{}])[0].get("message", "the gateway answered with data"))
    link = c.gql('mutation { createShareLink(vehicleId: "%s") { id expiresAt url } }' % s.get("vehicle_id")).get("data", {}).get("createShareLink", {})
    code, page = Client().call("GET", link.get("url", URL["sharing"] + "/s/none") + "?format=json")
    seen = json.loads(page) if code == 200 else {}
    keys = sorted({k for r in seen.get("service_records", []) for k in r})
    places, trips = seen.get("locations") or [], seen.get("trips")
    note = "fields: %s" % ", ".join(keys)
    if trips is not None:
        note += "; plus %d trip summaries" % len(trips) if trips else "; the code asked for trip summaries and the deployment gave it no store"
    row(code == 200 and "description" in keys and not places, "A mechanic's link never shows where the vehicle has been (P2)",
        "the link shows %d GPS points" % len(places) if places else note if code == 200 else "the link answered %d" % code)
    stored = raw_points(driver)
    code = c.call("DELETE", URL["ingest"] + "/drivers/%s/points" % driver, None, auth)[0]
    for _ in range(20):
        if raw_points(driver) == 0:
            break
        time.sleep(0.5)
    c.call("POST", URL["ingest"] + "/points", dict(points[0], point_id="late-" + run), auth)
    time.sleep(3)
    left = raw_points(driver)
    row(code == 202 and stored >= 12 and left == 0, "Deleting location history removes every GPS point for good (P5)",
        "%d stored before, %d after, and a late point was dropped" % (stored, left))
    text = logs_text()
    hits = [w for w in ("47.25", "-122.44", "driver2@lab.example", s.get("ingest_token", "no-token")) if w in text]
    row(bool(text.strip()) and not hits, "No log line carries a coordinate, an email or a token (P6)",
        "%d log lines read" % len(text.splitlines()) if not hits else "found in the logs: %s" % ", ".join(hits))

    width = max(len(r[1]) for r in rows)
    print()
    for status, what, detail in rows:
        print("  %-4s  %-*s  %s" % (status, width, what, detail))
    print("\nResult: %s" % ("the app behaves as its proofs say" if not failed else "%d check%s failed" % (failed, "" if failed == 1 else "s")))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "up":
        up()
    elif cmd == "check":
        check()
    elif cmd == "down":
        down()
    elif cmd == "logs":
        print(logs_text())
    else:
        sys.exit(__doc__)
