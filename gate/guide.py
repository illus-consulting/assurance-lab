#!/usr/bin/env python3
"""The interactive guide.

  guide.py           serve the guide at http://localhost:8090 with live gate results
  guide.py --write   write guide/index.html, a copy that opens straight from disk

The page is drawn from the lab's own files: the CALM architecture, data flows and classes of each
seed repo, the exercise patches, the policy repo's proofs and WALKTHROUGH.md.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent
WORK = Path(os.environ.get("LAB_WORK", LAB / "work"))
STATE = Path(os.environ.get("LAB_STATE", LAB / ".lab"))
REPOS = ["trips", "prediction", "sharing", "gateway"]
LABEL = {"data-dictionary": "Data dictionary", "data-flows": "Data flows", "contracts": "Contracts", "calm": "CALM", "oscal": "OSCAL evidence", "deployment": "Deployment",
         "policy-owned": "Policy-owned", "unit-tests": "Unit tests", "tla": "TLA+ proof", "lean": "Lean proof", "trace": "Trace", "model": "Model"}


def load(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def repo_view(d):
    """What the diagram needs from one repo: nodes, connections, the columns on each, and column classes."""
    arch = load(d / "architecture.calm.json", {})
    flows = {f["relationship"]: f.get("columns", []) for f in (load(d / "flows.json", {}) or {}).get("flows", [])}
    rels = []
    for r in arch.get("relationships", []):
        c = r.get("relationship-type", {}).get("connects", {})
        rels.append({"id": r.get("unique-id"), "desc": r.get("description", ""), "src": c.get("source", {}).get("node"),
                     "dst": c.get("destination", {}).get("node"), "controls": sorted(r.get("controls", {})), "columns": flows.get(r.get("unique-id"), [])})
    return {"nodes": [{"id": n["unique-id"], "type": n.get("node-type", ""), "name": n.get("name", n["unique-id"]), "desc": n.get("description", "")}
                      for n in arch.get("nodes", [])],
            "rels": rels, "classes": load(d / "data-classification.json", {})}


def steps():
    """Splits WALKTHROUGH.md into steps. Each exercise is split at its first two code blocks so the page can ask for a prediction."""
    text = (LAB / "WALKTHROUGH.md").read_text()
    out = []
    for part in re.split(r"(?m)^(?=##+ )", text):
        m = re.match(r"(##+) (.*)\n", part)
        if not m or m.group(2).startswith("Answers"):
            continue
        title, body = m.group(2).strip(), part[m.end():].strip()
        ex = re.match(r"(E\d+)\. (.*)", title)
        if ex:
            pieces = re.split(r"(?ms)^(```.*?^```)\n?", body, maxsplit=1)
            intro, commands, rest = (pieces + ["", ""])[:3]
            out.append({"kind": "exercise", "ex": ex.group(1), "title": ex.group(2), "intro": intro.strip(), "commands": commands, "rest": rest.strip()})
        elif body:
            out.append({"kind": "section", "title": re.sub(r"^\d+\.\s*", "", title), "md": body})
    return out


def build_data():
    seed = LAB / "seed"
    policy = seed / "policy"
    proofs = load(policy / "proofs.json", {}).get("proofs", [])
    tool = {p["id"]: p["tool"] for p in proofs}
    data = {"repos": {r: repo_view(seed / r) for r in REPOS}, "variants": {}, "exercises": [],
            "policy": {"order": load(policy / "classes.json", {}).get("order", []), "required": load(policy / "calm" / "required-by-class.json", {}),
                       "proofs": [{k: p.get(k) for k in ("id", "title", "tool", "service", "min_class")} for p in proofs]},
            "steps": steps(), "labels": sorted(set(LABEL.values()), key=list(LABEL.values()).index)}
    for e in load(LAB / "exercises" / "index.json", {}).get("exercises", []):
        fails = []
        for f in e.get("expect_fail", []):
            kind, _, pid = f.partition(":")
            fails.append(LABEL.get(tool.get(pid, kind) if kind == "proof" else kind, f))
        data["exercises"].append({"id": e["id"], "repo": e["repo"], "branch": e["branch"], "title": e["title"], "fails": sorted(set(fails)), "checks": e.get("expect_fail", [])})
        if e["repo"] not in REPOS:
            continue
        tmp = Path(tempfile.mkdtemp(prefix="lab-guide-"))
        try:
            shutil.copytree(str(seed / e["repo"]), str(tmp / "r"))
            r = subprocess.run(["git", "apply", "-p2", str(LAB / "exercises" / e["patch"])], cwd=str(tmp / "r"), capture_output=True)
            if r.returncode == 0:
                view = repo_view(tmp / "r")
                if view != data["repos"][e["repo"]]:
                    data["variants"][e["id"]] = view
        finally:
            shutil.rmtree(str(tmp), ignore_errors=True)
    return data


def page(live):
    html = (LAB / "guide" / "template.html").read_text()
    blob = json.dumps(build_data()).replace("</", "<\\/")
    return html.replace("/*DATA*/null", blob).replace("/*LIVE*/false", "true" if live else "false")


def live_state():
    repos = {}
    for r in REPOS + ["policy"]:
        branch = ""
        if (WORK / r / ".git").exists():
            branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=str(WORK / r), capture_output=True, text=True).stdout.strip()
        res = STATE / "last" / r / "results.json"
        results = load(res, [])
        repos[r] = {"branch": branch, "when": int(res.stat().st_mtime) if res.exists() else 0,
                    "results": [{"check": x.get("check"), "status": x.get("status"), "summary": x.get("summary", "")} for x in results]}
    return {"setup": (WORK / "trips").is_dir(), "app": (STATE / "app" / "env").exists(), "forge": (STATE / "forge").is_dir(), "repos": repos}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            body, kind = page(True).encode(), "text/html; charset=utf-8"
        elif self.path == "/api/state":
            body, kind = json.dumps(live_state()).encode(), "application/json"
        elif re.fullmatch(r"/docs/img/[\w.-]+\.(png|gif)", self.path) and (LAB / self.path[1:]).is_file():
            body, kind = (LAB / self.path[1:]).read_bytes(), "image/" + self.path.rsplit(".", 1)[1]
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    if "--write" in sys.argv:
        (LAB / "guide" / "index.html").write_text(page(False))
        print("wrote guide/index.html")
    else:
        port = int(os.environ.get("LAB_GUIDE_PORT", 8090))
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        print("The guide is at http://localhost:%d  (Ctrl-C stops it)" % port)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print()
