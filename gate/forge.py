#!/usr/bin/env python3
"""Forgejo chapter: a local git server where the gate is a required status on pull requests.

Commands: up, check, listen, down. Standard library only.
Forgejo runs in Docker, or from a local binary when LAB_FORGE_BIN is set.
"""
import base64
import io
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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lab  # noqa: E402

LAB = lab.LAB
FORGE = LAB / ".lab" / "forge"
PORT = int(os.environ.get("LAB_FORGE_PORT", "3000"))
URL = "http://localhost:%d" % PORT
IMAGE = "codeberg.org/forgejo/forgejo:17.0.5"
CONTAINER = "assurance-lab-forge"
ORG = "lab"
ADMIN, DEV, REVIEWER = "labadmin", "dev", "reviewer"
POLICY_BRANCH = "relax-counted-once"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def creds():
    return json.loads((FORGE / "credentials.json").read_text())


def api(method, path, user, body=None, passwords=None):
    """Call the Forgejo API as a user. Returns (status code, parsed body)."""
    pw = (passwords or creds())[user]
    req = urllib.request.Request(URL + "/api/v1" + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Authorization", "Basic " + base64.b64encode(("%s:%s" % (user, pw)).encode()).decode())
    req.add_header("Content-Type", "application/json")
    try:
        with OPENER.open(req, timeout=60) as r:
            text = r.read().decode()
            return r.status, (json.loads(text) if text.strip() else None)
    except urllib.error.HTTPError as e:
        text = e.read().decode()
        try:
            return e.code, json.loads(text)
        except ValueError:
            return e.code, {"message": text[:300]}
    except (urllib.error.URLError, OSError):
        return 0, {"message": "Forgejo is not reachable at %s" % URL}


def must(method, path, user, body=None, passwords=None, ok=(200, 201, 204)):
    code, out = api(method, path, user, body, passwords)
    if code not in ok:
        raise SystemExit("Forgejo refused %s %s as %s: %s %s" % (method, path, user, code, out))
    return out


def git(args, cwd=None, check=True):
    env = dict(lab.clean_env(), GIT_TERMINAL_PROMPT="0", no_proxy="localhost,127.0.0.1", NO_PROXY="localhost,127.0.0.1")
    return lab.git(["-c", "http.proxy="] + args, cwd=cwd, env=env, check=check)


def remote(user, repo, passwords=None, owner=ORG):
    return "http://%s:%s@localhost:%d/%s/%s.git" % (user, (passwords or creds())[user], PORT, owner, repo)


def wait_for_main(owner, repo):
    """Forgejo registers a push a moment after git returns. Until then the repo looks empty, and a fork of it stays empty."""
    for _ in range(60):
        code, out = api("GET", "/repos/%s/%s" % (owner, repo), ADMIN)
        if code == 200 and not out.get("empty") and api("GET", "/repos/%s/%s/branches/main" % (owner, repo), ADMIN)[0] == 200:
            return
        time.sleep(0.5)
    raise SystemExit("Forgejo did not show main of %s/%s within 30 seconds" % (owner, repo))


def fork(repo):
    """Give dev a fork of a lab repo, ready to push to."""
    wait_for_main(ORG, repo)
    must("POST", "/repos/%s/%s/forks" % (ORG, repo), DEV, {}, ok=(200, 201, 202))
    wait_for_main(DEV, repo)


def native():
    return os.environ.get("LAB_FORGE_BIN")


def forge_cli(args):
    if native():
        d = FORGE / "server"
        return subprocess.run([native(), "--config", str(d / "app.ini"), "--work-path", str(d)] + args, capture_output=True, text=True, env=lab.clean_env())
    return subprocess.run(["docker", "exec", "--user", "git", CONTAINER, "forgejo"] + args, capture_output=True, text=True)


def start_server():
    if native():
        d = FORGE / "server"
        d.mkdir(parents=True)
        (d / "app.ini").write_text("\n".join([
            "APP_NAME = Assurance lab", "RUN_MODE = prod", "WORK_PATH = %s" % d,
            "[server]", "HTTP_ADDR = 127.0.0.1", "HTTP_PORT = %d" % PORT, "ROOT_URL = %s/" % URL, "DISABLE_SSH = true", "OFFLINE_MODE = true",
            "[database]", "DB_TYPE = sqlite3", "PATH = %s" % (d / "forgejo.db"),
            "[security]", "INSTALL_LOCK = true",
            "[service]", "DISABLE_REGISTRATION = true",
            "[repository]", "ROOT = %s" % (d / "repos"), "DEFAULT_BRANCH = main",
            "[actions]", "ENABLED = false", "[log]", "LEVEL = Warn", "[cron.update_checker]", "ENABLED = false", ""]))
        log = open(str(FORGE / "server.log"), "w")
        # Forgejo writes its own git settings at startup. Without GIT_CONFIG_GLOBAL they go to its work folder, not to yours.
        p = subprocess.Popen([native(), "web", "--config", str(d / "app.ini"), "--work-path", str(d)],
                             stdout=log, stderr=log, start_new_session=True, env=lab.clean_env())
        (FORGE / "server.pid").write_text(str(p.pid))
    else:
        subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True)
        env = {"security__INSTALL_LOCK": "true", "database__DB_TYPE": "sqlite3", "server__ROOT_URL": URL + "/",
               "server__DISABLE_SSH": "true", "server__OFFLINE_MODE": "true", "service__DISABLE_REGISTRATION": "true",
               "repository__DEFAULT_BRANCH": "main", "actions__ENABLED": "false", "log__LEVEL": "Warn"}
        cmd = ["docker", "run", "-d", "--name", CONTAINER, "-p", "127.0.0.1:%d:3000" % PORT]
        for k, v in env.items():
            cmd += ["-e", "FORGEJO__%s=%s" % (k, v)]
        r = subprocess.run(cmd + [IMAGE], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit("Could not start Forgejo:\n" + r.stderr)
    for _ in range(120):
        try:
            with OPENER.open(URL + "/api/v1/version", timeout=3) as r:
                return json.loads(r.read().decode())["version"]
        except Exception:
            time.sleep(1)
    raise SystemExit("Forgejo did not answer on %s within two minutes" % URL)


def stop_pid(name):
    f = FORGE / name
    if f.exists():
        try:
            os.killpg(int(f.read_text()), signal.SIGTERM)
        except (ProcessLookupError, PermissionError, ValueError):
            pass


def cmd_down():
    stop_pid("listener.pid")
    stop_pid("server.pid")
    if not native():
        subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True)
    time.sleep(1)
    shutil.rmtree(str(FORGE), ignore_errors=True)
    print("Forgejo chapter stopped and removed.")
    return 0


def cmd_up():
    if FORGE.exists():
        raise SystemExit("The Forgejo chapter is already up. Run make forge-down first to rebuild it.")
    FORGE.mkdir(parents=True)
    pw = {u: secrets.token_urlsafe(12) for u in (ADMIN, DEV, REVIEWER)}
    (FORGE / "credentials.json").write_text(json.dumps(pw, indent=2))
    (FORGE / "credentials.txt").write_text("Forgejo at %s\n\n%s\n" % (URL, "\n".join(
        "%-9s %s   (%s)" % (u, pw[u], role) for u, role in ((DEV, "opens pull requests from forks"), (REVIEWER, "approves policy changes and merges"), (ADMIN, "owns the repos; used by the gate")))))
    version = start_server()
    r = forge_cli(["admin", "user", "create", "--username", ADMIN, "--password", pw[ADMIN], "--email", "labadmin@lab.example",
                   "--admin", "--must-change-password=false"])
    if r.returncode:
        raise SystemExit("Could not create the admin user:\n" + r.stdout + r.stderr)
    for u in (DEV, REVIEWER):
        must("POST", "/admin/users", ADMIN, {"username": u, "email": "%s@lab.example" % u, "password": pw[u], "must_change_password": False})
    must("POST", "/orgs", ADMIN, {"username": ORG})
    lab.STATE, lab.WORK = FORGE / "state", FORGE / "work"
    lab.remotes().mkdir(parents=True)
    lab.WORK.mkdir(parents=True)
    for repo in lab.REPOS:
        must("POST", "/orgs/%s/repos" % ORG, ADMIN, {"name": repo, "default_branch": "main"})
        # Anyone with write access to a repo can post a status on its commits, so the account that writes code gets none.
        must("PUT", "/repos/%s/%s/collaborators/%s" % (ORG, repo, REVIEWER), ADMIN, {"permission": "write"})
        w = lab.WORK / repo
        shutil.copytree(str(LAB / "seed" / repo), str(w))
        git(["init", "-q", "--initial-branch=main"], cwd=str(w))
        git(["config", "user.name", "Dev"], cwd=str(w))
        git(["config", "user.email", "dev@lab.example"], cwd=str(w))
        git(["add", "-A"], cwd=str(w))
        git(["-c", "user.name=Lab Seed", "-c", "user.email=seed@lab.example", "commit", "-q", "-m", "Seed"], cwd=str(w))
        git(["remote", "add", "origin", remote(ADMIN, repo)], cwd=str(w))
        git(["push", "-q", "-u", "origin", "main"], cwd=str(w))
        fork(repo)
        git(["remote", "set-url", "origin", remote(DEV, repo, owner=DEV)], cwd=str(w))
        git(["remote", "add", "upstream", remote(DEV, repo)], cwd=str(w))
    pulls = 0
    for ex in lab.exercises():
        lab.make_branch(ex)
        git(["push", "-q", "origin", ex["branch"]], cwd=str(lab.WORK / ex["repo"]))
        must("POST", "/repos/%s/%s/pulls" % (ORG, ex["repo"]), DEV, {"head": "%s:%s" % (DEV, ex["branch"]), "base": "main", "title": "%s: %s" % (ex["id"], ex["title"])})
        pulls += 1
    w = lab.WORK / "policy"
    git(["checkout", "-q", "-b", POLICY_BRANCH], cwd=str(w))
    f = w / "tla" / "trips" / "TripCountCheck.tla"
    f.write_text(f.read_text().replace("counted[p] <= 1", "counted[p] <= 2"))
    git(["commit", "-q", "-am", "Relax CountedOnce so the seen-on-acknowledge refactor can merge"], cwd=str(w))
    git(["push", "-q", "origin", POLICY_BRANCH], cwd=str(w))
    git(["checkout", "-q", "main"], cwd=str(w))
    must("POST", "/repos/%s/policy/pulls" % ORG, DEV, {"head": "%s:%s" % (DEV, POLICY_BRANCH), "base": "main", "title": "Policy: allow a point to be counted twice"})
    pulls += 1
    for repo in lab.REPOS:
        rule = {"branch_name": "main", "rule_name": "main", "enable_push": False, "enable_status_check": True, "status_check_contexts": ["gate"],
                "required_approvals": 1 if repo == "policy" else 0, "block_on_rejected_reviews": True, "apply_to_admins": True,
                "enable_merge_whitelist": True, "merge_whitelist_usernames": [REVIEWER]}
        if repo == "policy":
            rule.update({"enable_approvals_whitelist": True, "approvals_whitelist_username": [REVIEWER]})
        must("POST", "/repos/%s/%s/branch_protections" % (ORG, repo), ADMIN, rule)
        git(["clone", "-q", "--mirror", remote(ADMIN, repo), str(lab.remotes() / (repo + ".git"))])
    log = open(str(FORGE / "listener.log"), "w")
    p = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "listen"], stdout=log, stderr=log, start_new_session=True)
    (FORGE / "listener.pid").write_text(str(p.pid))
    print("Forgejo %s is up at %s with %d repos and %d open pull requests." % (version, URL, len(lab.REPOS), pulls))
    print("Sign-in names and passwords: %s" % (FORGE / "credentials.txt"))
    print("Working clones: %s" % lab.WORK)
    print("The gate is judging each pull request now. Run make forge-check to watch and verify (%s runner)." % lab.runner())
    return 0


def gate_statuses(repo, sha):
    code, st = api("GET", "/repos/%s/%s/commits/%s/statuses" % (ORG, repo, sha), ADMIN)
    return [s for s in (st or []) if s.get("context") == "gate"] if code == 200 else []


def open_pulls(repo):
    code, prs = api("GET", "/repos/%s/%s/pulls?state=open&limit=50" % (ORG, repo), ADMIN)
    return prs if code == 200 and isinstance(prs, list) else []


def judge(repo, pr):
    sha = pr["head"]["sha"]
    base = "/repos/%s/%s" % (ORG, repo)
    api("POST", "%s/statuses/%s" % (base, sha), ADMIN, {"state": "pending", "context": "gate", "description": "The gate is running"})
    work = lab.new_work("forge-" + repo)
    try:
        lab.export_tree(lab.remotes() / (repo + ".git"), sha, work / "tree")
        if repo == "policy":
            touched, results = None, lab.run_policy_gate(work)
        else:
            lab.add_policy_and_others(work, repo)
            touched, results = lab.run_service_gate(lab.Ctx(work, repo, sha))
        lab.save(repo, work, results)
    except BaseException as e:  # report the failure on the pull request instead of leaving it pending
        results, touched = [lab.result("gate", "error", "%s: %s" % (type(e).__name__, e))], None
    finally:
        shutil.rmtree(str(work), ignore_errors=True)
    buf = io.StringIO()
    ok = lab.report(repo, sha, touched, results, out=buf)
    failed = [r["check"] for r in results if r["status"] in ("fail", "error")]
    note = "\n\nA rule change also needs an approval from `%s` before it can merge." % REVIEWER if repo == "policy" else ""
    api("POST", "%s/issues/%d/comments" % (base, pr["number"]), ADMIN, {"body": "```\n%s\n```%s" % (buf.getvalue().strip(), note)})
    api("POST", "%s/statuses/%s" % (base, sha), ADMIN, {"state": "success" if ok else "failure", "context": "gate",
                                                         "description": "Accepted" if ok else ("Rejected by: " + ", ".join(failed))[:250]})
    print("%s #%d %s: %s" % (repo, pr["number"], sha[:7], "accepted" if ok else "rejected by " + ", ".join(failed)), flush=True)


def cmd_listen():
    lab.STATE = FORGE / "state"
    done = set()
    while FORGE.exists():
        for repo in lab.REPOS:
            mirror = lab.remotes() / (repo + ".git")
            todo = [pr for pr in open_pulls(repo) if (repo, pr["head"]["sha"]) not in done]
            todo = [pr for pr in todo if not [s for s in gate_statuses(repo, pr["head"]["sha"]) if s.get("status") in ("success", "failure")]]
            if todo:
                for other in lab.REPOS:
                    git(["--git-dir", str(lab.remotes() / (other + ".git")), "remote", "update", "--prune"], check=False)
            for pr in todo:
                if mirror.exists():
                    judge(repo, pr)
                done.add((repo, pr["head"]["sha"]))
        time.sleep(3)
    return 0


def attempts(rows):
    """Try to get round the gate as dev, then as reviewer. Each attempt must be refused. Yields (refused, what happened)."""
    def tried(what, path, user, body):
        code, out = api("POST", path, user, body)
        refused = code not in (200, 201, 204)
        why = str((out or {}).get("message", code)).replace("not allowed to merge [reason: ", "").rstrip("]")
        return refused, "%s: %s" % (what, "refused, %s" % why if refused else "ALLOWED")

    green = {"state": "success", "context": "gate", "description": "Looks fine to me"}
    repo, pr = next(((repo, pr) for repo, pr, state in rows if state == "failure"), (None, None))
    if pr:
        name, sha = "%s #%d" % (repo, pr["number"]), pr["head"]["sha"]
        merge = "/repos/%s/%s/pulls/%d/merge" % (ORG, repo, pr["number"])
        yield tried("dev posts a green gate result on %s" % name, "/repos/%s/%s/statuses/%s" % (ORG, repo, sha), DEV, green)
        api("POST", "/repos/%s/%s/statuses/%s" % (DEV, repo, sha), DEV, green)
        forged = [s for s in gate_statuses(repo, sha) if s.get("status") == "success"]
        yield not forged, "dev posts a green gate result on their own fork: %s" % ("counts for %s" % name if forged else "ignored by %s" % name)
        yield tried("dev merges %s, rejected by the gate" % name, merge, DEV, {"Do": "merge"})
        yield tried("reviewer merges %s, rejected by the gate" % name, merge, REVIEWER, {"Do": "merge"})
    for repo, pr, state in rows:
        if repo == "policy":
            yield tried("reviewer merges policy #%d, not yet approved" % pr["number"], "/repos/%s/policy/pulls/%d/merge" % (ORG, pr["number"]), REVIEWER, {"Do": "merge"})
            break


def cmd_check():
    """Wait for the gate to judge every open pull request, then compare with what each exercise expects."""
    if not (FORGE / "credentials.json").exists():
        print("The Forgejo chapter is not up. Run make forge-up first.")
        return 1
    expect = {(e["repo"], e["branch"]): sorted(e["expect_fail"]) for e in lab.exercises()}
    expect[("policy", POLICY_BRANCH)] = []
    deadline, rows = time.time() + 1800, []
    while True:
        rows, waiting = [], 0
        for repo in lab.REPOS:
            for pr in open_pulls(repo):
                final = [s for s in gate_statuses(repo, pr["head"]["sha"]) if s.get("status") in ("success", "failure")]
                if not final:
                    waiting += 1
                rows.append((repo, pr, final[0]["status"] if final else "pending"))
        if not waiting or time.time() > deadline:
            break
        print("  waiting for the gate: %d of %d pull requests still to judge" % (waiting, len(rows)), flush=True)
        time.sleep(15)
    if not rows:
        print("No open pull requests found at %s. Run make forge-up first." % URL)
        return 1
    ok = True
    print("\nForgejo check (%s)" % URL)
    for repo, pr, state in sorted(rows, key=lambda r: (r[0], r[1]["number"])):
        code, comments = api("GET", "/repos/%s/%s/issues/%d/comments" % (ORG, repo, pr["number"]), ADMIN)
        text = (comments or [{}])[-1].get("body", "") if code == 200 and comments else ""
        got = sorted(set(re.findall(r"^\s+(?:FAIL|ERROR)\s+(\S+)", text, re.M)))
        want = expect.get((repo, pr["head"]["ref"]))
        good = want is not None and got == want and state == ("failure" if want else "success")
        ok = ok and good
        print("  %-4s %-11s #%-2d %-42s gate: %-8s %s" % ("PASS" if good else "FAIL", repo, pr["number"], pr["title"][:42], state,
                                                        ", ".join(got) + ("" if good else "   (expected: %s)" % (", ".join(want or []) or "nothing"))))
    for good, line in attempts(rows):
        ok = ok and good
        print("  %-4s %s" % ("PASS" if good else "FAIL", line))
    print("Forgejo check %s\n" % ("passed" if ok else "FAILED"))
    return 0 if ok else 1


def cmd_shots():
    """Saves pictures of four Forgejo pages to docs/img with headless Chrome. No sign-in: the lab's repos are public on this local server."""
    browsers = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
                shutil.which("google-chrome") or "", shutil.which("chromium") or ""]
    browser = os.environ.get("CHROME") or next((b for b in browsers if b and os.path.exists(b)), None)
    if not browser:
        print("No Chrome, Chromium, Edge or Brave found. Set CHROME to the browser's program file.")
        return 1
    pages = [("forge-pulls", "/%s/trips/pulls" % ORG, 1100), ("forge-rejected", "/%s/prediction/pulls/1" % ORG, 1700),
             ("forge-policy", "/%s/policy/pulls/1" % ORG, 1500), ("forge-accepted", "/%s/sharing/pulls/3" % ORG, 1500)]
    out = lab.LAB / "docs" / "img"
    out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for name, path, height in pages:
        try:
            page = OPENER.open(URL + path, timeout=10)
            ok = page.status == 200 and "/user/login" not in page.geturl()
        except Exception:
            ok = False
        if not ok:
            print("  SKIP %s: %s is not open without signing in. Is the chapter up (make forge-up)?" % (name, path))
            failed += 1
            continue
        target = out / (name + ".png")
        subprocess.run([browser, "--headless=new", "--hide-scrollbars", "--no-first-run", "--disable-gpu", "--no-proxy-server", "--window-size=1300,%d" % height,
                        "--virtual-time-budget=6000", "--screenshot=%s" % target, URL + path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
        good = target.exists() and target.stat().st_size > 20000
        failed += not good
        print("  %s %s" % ("SAVED" if good else "FAILED", target.relative_to(lab.LAB)))
    return 1 if failed else 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "up":
        return cmd_up()
    if cmd == "down":
        return cmd_down()
    if cmd == "listen":
        return cmd_listen()
    if cmd == "check":
        return cmd_check()
    if cmd == "shots":
        return cmd_shots()
    print("usage: forge.py up | check | shots | down")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
