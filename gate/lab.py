#!/usr/bin/env python3
"""Assurance lab: setup, the gate, the push hook and the self-test.

Standard library only, Python 3.9+. Tools (data-dict, trestle, calm, TLC, lake)
run through run_tool(), either in the lab's container images or natively.
"""
import datetime
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path, PurePosixPath

LAB = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("LAB_STATE", str(LAB / ".lab")))
WORK = Path(os.environ.get("LAB_WORK", str(LAB / "work")))
SERVICES = ["trips", "prediction", "sharing", "gateway"]
REPOS = ["policy"] + SERVICES
ZERO = "0" * 40
ANSI = re.compile(r"\x1b\[[0-9;]*m")


# ---------------------------------------------------------------- helpers

def remotes():
    return STATE / "remotes"


def clean_env():
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def git(args, cwd=None, env=None, check=True):
    r = subprocess.run(["git"] + args, cwd=cwd, env=env if env is not None else clean_env(),
                       capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit("git %s failed:\n%s%s" % (" ".join(args), r.stdout, r.stderr))
    return r


def export_tree(gitdir, rev, dest, env=None):
    dest.mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen(["git", "--git-dir", str(gitdir), "archive", rev],
                         stdout=subprocess.PIPE, env=env if env is not None else clean_env())
    t = subprocess.run(["tar", "-x", "-C", str(dest)], stdin=p.stdout)
    p.wait()
    if p.returncode or t.returncode:
        raise SystemExit("could not export %s from %s" % (rev, gitdir))


def load(path):
    with open(path) as f:
        return json.load(f)


def runner():
    r = os.environ.get("LAB_RUNNER")
    if r in ("docker", "native"):
        return r
    if shutil.which("docker") and subprocess.run(
            ["docker", "image", "inspect", "assurance-lab-py"], capture_output=True).returncode == 0:
        return "docker"
    return "native"


def run_tool(image, argv, work, subdir="."):
    """Run a tool with the work folder as its root. Returns (exit code, stdout, stderr)."""
    if runner() == "docker":
        cmd = ["docker", "run", "--rm", "-v", "%s:/w" % work, "-w", str(PurePosixPath("/w") / subdir),
               "assurance-lab-%s" % image] + argv
        cwd, env = None, None
    else:
        cmd, cwd = argv, str(Path(work) / subdir)
        env = dict(os.environ, LAB_STATE=str(STATE),
                   LAB_TLA_JAR=os.environ.get("LAB_TLA_JAR", str(LAB / ".lab" / "tools" / "tla2tools.jar")),
                   PATH=str(LAB / "gate" / "native-bin") + os.pathsep + os.environ.get("PATH", ""))
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=1200)
    except FileNotFoundError as e:
        return 127, "", "tool not found: %s" % e
    except subprocess.TimeoutExpired:
        return 124, "", "timed out"
    return r.returncode, ANSI.sub("", r.stdout), ANSI.sub("", r.stderr)


class Ctx:
    def __init__(self, work, service, sha, run_all=False):
        self.work = Path(work)
        self.tree = self.work / "tree"
        self.policy = self.work / "policy"
        self.others = self.work / "others"
        self.service = service
        self.sha = sha
        self.run_all = run_all
        self.logs = self.work / "results"
        self.logs.mkdir(parents=True, exist_ok=True)
        self.classes = load(self.policy / "classes.json")

    def rank(self, c):
        return self.classes["order"].index(c)

    def class_of(self, ref):
        svc, col = ref.split(":", 1) if ":" in ref else (self.service, ref)
        base = self.tree if svc == self.service else self.others / svc
        f = base / "data-classification.json"
        if not f.exists():
            return None
        return load(f).get(col)

    def log(self, name, text):
        p = self.logs / (name.replace(":", "-") + ".log")
        p.write_text(text)
        return str(p)


def result(check, status, summary, detail=None, log=None):
    return {"check": check, "status": status, "summary": summary, "detail": detail or [], "log": log}


def touched_class(ctx):
    best = ctx.classes["order"][0]
    f = ctx.tree / "flows.json"
    if not f.exists():
        return best
    for flow in load(f).get("flows", []):
        for col in flow.get("columns", []):
            c = ctx.class_of(col)
            if c in ctx.classes["order"] and ctx.rank(c) > ctx.rank(best):
                best = c
    return best


# ---------------------------------------------------------------- checks

def check_datadict(ctx):
    name = "data-dictionary"
    if not (ctx.tree / "data-dict.yaml").exists():
        return result(name, "fail", "data-dict.yaml is missing")
    rc, out, err = run_tool("py", ["data-dict", "validate-spec", "tree"], ctx.work)
    log = ctx.log(name, out + err)
    if rc == 127:
        return result(name, "error", "data-dict tool is not available", log=log)
    if rc:
        first = next((l for l in (out + err).splitlines() if l.startswith("error")), "validation failed")
        return result(name, "fail", "data-dict.yaml does not follow the spec", [first], log)
    rc, out, err = run_tool("py", ["data-dict", "export-spec", "tree"], ctx.work)
    line = next((l for l in out.splitlines() if l.startswith("{")), None)
    if rc or not line:
        return result(name, "error", "could not read data-dict.yaml", log=log)
    spec = json.loads(line)
    cols, restricted = set(), set()
    for t in spec.get("tables", []):
        for c in t.get("columns", []):
            ref = "%s.%s" % (t["name"], c["name"])
            cols.add(ref)
            if c.get("display") == "restricted":
                restricted.add(ref)
    cf = ctx.tree / "data-classification.json"
    classes = load(cf) if cf.exists() else {}
    problems = []
    for ref in sorted(cols):
        c = classes.get(ref)
        if c is None:
            problems.append("%s has no sensitivity class" % ref)
        elif c not in ctx.classes["order"]:
            problems.append("%s has unknown class '%s'" % (ref, c))
        elif ctx.rank(c) >= ctx.rank(ctx.classes["restricted_from"]) and ref not in restricted:
            problems.append("%s is %s but not marked display: restricted" % (ref, c))
    for ref in sorted(set(classes) - cols):
        problems.append("%s is classified but not in the dictionary" % ref)
    sql = ctx.tree / "db" / "schema.sql"
    if sql.exists():
        for m in re.finditer(r"CREATE TABLE (\w+) \((.*?)\);", sql.read_text(), re.S):
            for row in m.group(2).split(","):
                col = row.split()[0] if row.split() else ""
                if col and col.upper() not in ("PRIMARY", "FOREIGN", "UNIQUE") and "%s.%s" % (m.group(1), col) not in cols:
                    problems.append("%s.%s is in db/schema.sql but not in the dictionary" % (m.group(1), col))
    if problems:
        return result(name, "fail", problems[0], problems, log)
    return result(name, "pass", "%d columns, all classified" % len(cols), log=log)


def check_flows(ctx):
    name = "data-flows"
    arch = load(ctx.tree / "architecture.calm.json")
    flows = load(ctx.tree / "flows.json")
    rel_ids = [r["unique-id"] for r in arch.get("relationships", [])]
    flow_ids = [f["relationship"] for f in flows.get("flows", [])]
    problems = []
    for r in rel_ids:
        if r not in flow_ids:
            problems.append("relationship %s is missing from flows.json" % r)
    for f in flow_ids:
        if f not in rel_ids:
            problems.append("flows.json lists %s, which is not in the architecture" % f)
    for f in flows.get("flows", []):
        for col in f.get("columns", []):
            if ctx.class_of(col) is None:
                problems.append("%s: column %s is not classified by its owner" % (f["relationship"], col))
    for d in flows.get("derivations", []):
        for col in [d["column"]] + d.get("from", []):
            if ctx.class_of(col) is None:
                problems.append("derivation of %s refers to unclassified column %s" % (d["column"], col))
    for field in flows.get("logs", []):
        if field.get("column") and ctx.class_of(field["column"]) is None:
            problems.append("log field %s refers to unclassified column %s" % (field["field"], field["column"]))
    if problems:
        return result(name, "fail", problems[0], problems)
    return result(name, "pass", "%d flows match the architecture" % len(flow_ids))


def check_contracts(ctx):
    """Published contracts must keep every field a consumer uses, and consumed fields must exist."""
    name = "contracts"
    problems, published, consumed = [], 0, 0
    cf = ctx.tree / "data-classification.json"
    own_classes = load(cf) if cf.exists() else {}
    own = {}
    if (ctx.tree / "contracts").is_dir():
        for f in sorted((ctx.tree / "contracts").glob("*.json")):
            c = load(f)
            own[c["name"]] = c
            published += 1
            for field, spec in c.get("fields", {}).items():
                if spec.get("column") not in own_classes:
                    problems.append("contract %s field %s points at %s, which is not in the data dictionary" % (c["name"], field, spec.get("column")))
    for other in SERVICES:
        f = ctx.others / other / "consumes.json"
        if other == ctx.service or not f.exists():
            continue
        for key, fields in load(f).items():
            provider, cname = key.split(":", 1)
            if provider != ctx.service:
                continue
            if cname not in own:
                problems.append("%s consumes contract %s, which this repo no longer publishes" % (other, cname))
                continue
            for field in fields:
                if field not in own[cname].get("fields", {}):
                    problems.append("%s consumes %s.%s, which this change removes" % (other, cname, field))
    mine = ctx.tree / "consumes.json"
    if mine.exists():
        for key, fields in load(mine).items():
            provider, cname = key.split(":", 1)
            pf = ctx.others / provider / "contracts" / (cname + ".json")
            if not pf.exists():
                problems.append("this repo consumes %s, which %s does not publish" % (cname, provider))
                continue
            offered = load(pf).get("fields", {})
            for field in fields:
                consumed += 1
                if field not in offered:
                    problems.append("this repo consumes %s.%s, which %s does not publish" % (cname, field, provider))
    api = ctx.tree / "api" / "openapi.json"
    if api.exists():
        doc = load(api)
        if not str(doc.get("openapi", "")).startswith("3.") or not doc.get("paths"):
            problems.append("api/openapi.json is not an OpenAPI 3 document with paths")
        for path, ops in doc.get("paths", {}).items():
            for verb, op in ops.items():
                if not op.get("responses"):
                    problems.append("api/openapi.json: %s %s declares no responses" % (verb.upper(), path))
        for sname, schema in doc.get("components", {}).get("schemas", {}).items():
            for prop, spec in schema.get("properties", {}).items():
                if spec.get("x-column") not in own_classes:
                    problems.append("api/openapi.json: %s.%s has no source column in the data dictionary" % (sname, prop))
    if problems:
        return result(name, "fail", problems[0], problems)
    return result(name, "pass", "%d published, %d consumed fields, all present" % (published, consumed))


def check_calm(ctx):
    name = "calm"
    rc, out, err = run_tool("calm", ["calm", "validate", "-p", "policy/calm/service.pattern.json",
                                     "-a", "tree/architecture.calm.json", "-u", "policy/calm/url-map.json",
                                     "--strict", "-f", "pretty"], ctx.work)
    log = ctx.log(name, out + err)
    if rc == 127:
        return result(name, "error", "calm tool is not available", log=log)
    problems = []
    lines = out.splitlines()
    for i, l in enumerate(lines):
        m = re.match(r"\s+(ERROR|WARN) (\S+): (.*)", l)
        if m:
            path = next((x.split("path:", 1)[1].strip() for x in lines[i + 1:i + 3] if "path:" in x), "")
            problems.append("%s %s" % (path, m.group(3)) if path else m.group(3))
    if rc and not problems:
        problems.append("calm validate exited %d" % rc)
    arch = load(ctx.tree / "architecture.calm.json")
    flows = {f["relationship"]: f for f in load(ctx.tree / "flows.json").get("flows", [])}
    need = load(ctx.policy / "calm" / "required-by-class.json")
    for rel in arch.get("relationships", []):
        rid = rel["unique-id"]
        ranks = [ctx.rank(c) for c in (ctx.class_of(col) for col in flows.get(rid, {}).get("columns", [])) if c]
        top = max(ranks) if ranks else 0
        required = set()
        for cls, ctrls in need.items():
            if ctx.rank(cls) <= top:
                required.update(ctrls)
        missing = sorted(required - set(rel.get("controls", {})))
        if missing:
            problems.append("%s carries %s data and lacks control %s" % (rid, ctx.classes["order"][top], ", ".join(missing)))
    if problems:
        return result(name, "fail", problems[0], problems, log)
    return result(name, "pass", "%d relationships meet the pattern and their class controls" % len(arch.get("relationships", [])), log=log)


def collect_evidence(arch, deploy):
    """Compare each declared control with the deployment file. Returns {control: [problems]}."""
    found = {}
    conns = deploy.get("connections", {})
    for rel in arch.get("relationships", []):
        rid = rel["unique-id"]
        for cid, ctrl in rel.get("controls", {}).items():
            probs = found.setdefault(cid, [])
            cfg = (ctrl.get("requirements") or [{}])[0].get("config", {})
            conn = conns.get(rid)
            if conn is None:
                probs.append("%s has no entry in deploy/deployment.json" % rid)
            elif cid == "sc-8":
                tls = conn.get("tls", {})
                if cfg.get("force-tls") and tls.get("forced") is not True:
                    probs.append("%s: architecture says force-tls=true, deployment has forced=%s" % (rid, json.dumps(tls.get("forced"))))
                if str(tls.get("min_version")) != str(cfg.get("min-tls-version")):
                    probs.append("%s: architecture says TLS %s, deployment has %s" % (rid, cfg.get("min-tls-version"), tls.get("min_version")))
            elif cid == "ac-3":
                if sorted(conn.get("identities", [])) != sorted(cfg.get("allowed-identities", [])):
                    probs.append("%s: architecture allows %s, deployment allows %s" % (rid, cfg.get("allowed-identities"), conn.get("identities")))
    return found


def assessment_results(ctx, found):
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    u = lambda: str(uuid.uuid4())
    obs, findings = [], []
    for cid in sorted(found):
        o = u()
        obs.append({"uuid": o, "description": "; ".join(found[cid]) or "Deployment file matches the architecture file for %s." % cid,
                    "methods": ["TEST"], "collected": now})
        findings.append({"uuid": u(), "title": cid, "description": "Gate evidence for %s" % cid,
                         "target": {"type": "objective-id", "target-id": cid,
                                    "status": {"state": "not-satisfied" if found[cid] else "satisfied"}},
                         "related-observations": [{"observation-uuid": o}]})
    return {"assessment-results": {
        "uuid": u(),
        "metadata": {"title": "%s gate assessment" % ctx.service, "last-modified": now, "version": "1.0.0", "oscal-version": "1.2.1"},
        "import-ap": {"href": "https://policy.lab.example/oscal/gate-assessment-plan.json"},
        "results": [{"uuid": u(), "title": "Gate run", "description": "Evidence collected by the gate for one commit", "start": now,
                     "props": [{"name": "commit-sha", "ns": "https://policy.lab.example/ns", "value": ctx.sha}],
                     "reviewed-controls": {"control-selections": [{"include-controls": [{"control-id": c} for c in sorted(found)]}]},
                     "observations": obs, "findings": findings}]}}


def check_oscal(ctx):
    name = "oscal"
    cd = ctx.tree / "oscal" / "component-definition.json"
    if not cd.exists():
        return result(name, "fail", "oscal/component-definition.json is missing")
    arch = load(ctx.tree / "architecture.calm.json")
    dep = ctx.tree / "deploy" / "deployment.json"
    found = collect_evidence(arch, load(dep) if dep.exists() else {})
    problems = []
    allowed = set(load(ctx.policy / "oscal" / "profile.json")["profile"]["imports"][0]["include-controls"][0]["with-ids"])
    implemented = set()
    for comp in load(cd)["component-definition"].get("components", []):
        for ci in comp.get("control-implementations", []):
            implemented.update(r.get("control-id") for r in ci.get("implemented-requirements", []))
    for cid in sorted(found):
        if cid not in allowed:
            problems.append("control %s is not in the policy profile" % cid)
        if cid not in implemented:
            problems.append("control %s is used in the architecture but not in the component definition" % cid)
    ws = ctx.work / "oscal-ws"
    (ws / "component-definitions" / ctx.service).mkdir(parents=True, exist_ok=True)
    (ws / "assessment-results" / ctx.service).mkdir(parents=True, exist_ok=True)
    shutil.copy(str(cd), str(ws / "component-definitions" / ctx.service / "component-definition.json"))
    ar = assessment_results(ctx, found)
    (ws / "assessment-results" / ctx.service / "assessment-results.json").write_text(json.dumps(ar, indent=2))
    shutil.copy(str(ws / "assessment-results" / ctx.service / "assessment-results.json"), str(ctx.logs / "assessment-results.json"))
    cmd = ("trestle init --local >/dev/null 2>&1; "
           "trestle validate -f component-definitions/%s/component-definition.json && "
           "trestle validate -f assessment-results/%s/assessment-results.json" % (ctx.service, ctx.service))
    rc, out, err = run_tool("py", ["sh", "-c", cmd], ctx.work, "oscal-ws")
    log = ctx.log(name, out + err)
    if rc == 127 or "trestle: not found" in err or "command not found" in err:
        return result(name, "error", "trestle tool is not available", log=log)
    if rc:
        bad = next((l for l in (out + err).splitlines() if "INVALID" in l or "required field" in l), "trestle validate exited %d" % rc)
        problems.append("OSCAL document is malformed: %s" % bad.strip()[:200])
    for cid in sorted(found):
        for p in found[cid]:
            problems.append("%s not satisfied: %s" % (cid, p))
    if problems:
        return result(name, "fail", problems[0], problems, log)
    return result(name, "pass", "%d controls satisfied for commit %s" % (len(found), ctx.sha[:7]), log=log)


def count(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def compose_services(path):
    """Reads one repo's deploy/compose.json into {service: {node, volumes, networks, ports}}."""
    out = {}
    if not Path(path).exists():
        return out
    for name, svc in load(path).get("services", {}).items():
        nets = [] if svc.get("network_mode") == "none" else list(svc.get("networks", []))
        out[name] = {"node": svc.get("labels", {}).get("calm.node"), "volumes": [str(v).split(":")[0] for v in svc.get("volumes", [])],
                     "readonly": {str(v).split(":")[0] for v in svc.get("volumes", []) if str(v).endswith(":ro")},
                     "networks": nets, "ports": bool(svc.get("ports"))}
    return out


def check_deployment(ctx):
    """The deployment may give a service only the stores, peers and open ports the architecture declares, and must give it those."""
    name = "deployment"
    mine = compose_services(ctx.tree / "deploy" / "compose.json")
    if not mine:
        return result(name, "fail", "deploy/compose.json is missing or declares no services")
    rules = load(ctx.policy / "deploy" / "stores.json")
    store_of, deployable = rules["volumes"], set(rules["deployable"])
    nodes, links, everyone, access = {}, set(), {}, {}
    trees = [ctx.tree] + ([d for d in sorted(ctx.others.iterdir()) if d.is_dir()] if ctx.others.exists() else [])
    for i, tree in enumerate(trees):
        arch = load(tree / "architecture.calm.json") if (tree / "architecture.calm.json").exists() else {}
        for n in arch.get("nodes", []):
            if i == 0 or n["unique-id"] not in nodes:
                nodes[n["unique-id"]] = n
        for r in arch.get("relationships", []):
            c = r.get("relationship-type", {}).get("connects", {})
            pair = frozenset((c.get("source", {}).get("node"), c.get("destination", {}).get("node")))
            links.add(pair)
            access.setdefault(pair, set())
            flows = load(tree / "flows.json").get("flows", []) if (tree / "flows.json").exists() else []
            access[pair].update(f.get("access") for f in flows if f.get("relationship") == r.get("unique-id"))
        if i:
            everyone.update({k: v for k, v in compose_services(tree / "deploy" / "compose.json").items()})
    everyone.update(mine)
    title = lambda n: nodes.get(n, {}).get("name", n)
    kind = lambda n: nodes.get(n, {}).get("node-type")
    linked = lambda a, b: frozenset((a, b)) in links
    problems, mounts, shared, ports = [], 0, 0, 0
    own = load(ctx.tree / "architecture.calm.json")
    deployed_nodes = {v["node"] for v in everyone.values()}
    for n in own.get("nodes", []):
        if n.get("node-type") in deployable and n["unique-id"] not in deployed_nodes:
            problems.append("%s is in the architecture and no service deploys it" % n.get("name", n["unique-id"]))
    for sname, svc in sorted(mine.items()):
        node = svc["node"]
        if kind(node) not in deployable:
            problems.append("service %s is not labelled with a service, function or job from the architecture" % sname)
            continue
        held = set()
        for vol in svc["volumes"]:
            store = store_of.get(vol)
            if not store:
                problems.append("service %s mounts volume %s, which the policy does not know as a store" % (sname, vol))
            elif not linked(node, store):
                problems.append("%s is given the %s, and the architecture declares no connection between them" % (title(node), title(store).lower()))
            else:
                held.add(store)
                mounts += 1
                declared = access.get(frozenset((node, store)), set()) - {None}
                readonly = vol in svc["readonly"]
                if not declared:
                    problems.append("flows.json does not say whether %s reads or writes the %s. Add \"access\": \"read\" or \"write\" to that flow" % (title(node), title(store).lower()))
                elif "write" not in declared and not readonly:
                    problems.append("%s is given the %s read-write, and flows.json says it only reads it" % (title(node), title(store).lower()))
                elif "write" in declared and readonly:
                    problems.append("flows.json says %s writes the %s, and the deployment gives it read-only" % (title(node), title(store).lower()))
        for store in sorted(set(store_of.values())):
            if linked(node, store) and store not in held:
                problems.append("the architecture connects %s to the %s, and the deployment does not give it that store" % (title(node), title(store).lower()))
        outside = any(linked(node, other) for other in nodes if kind(other) == "actor")
        if svc["ports"] and not outside:
            problems.append("%s publishes a port, and the architecture shows nobody outside connecting to it" % title(node))
        if outside and not svc["ports"]:
            problems.append("the architecture shows someone outside using %s, and the deployment publishes no port for it" % title(node))
        ports += bool(svc["ports"])
        for oname, other in sorted(everyone.items()):
            if oname == sname or other["node"] == node:
                continue
            together = set(svc["networks"]) & set(other["networks"])
            if together and not linked(node, other["node"]):
                problems.append("%s shares the network %s with %s, and the architecture declares no connection between them"
                                % (title(node), sorted(together)[0], title(other["node"])))
            if linked(node, other["node"]) and kind(other["node"]) in deployable:
                if together:
                    shared += 1
                else:
                    problems.append("the architecture connects %s to %s, and they share no network" % (title(node), title(other["node"])))
    if problems:
        return result(name, "fail", problems[0], problems[1:], ctx.log(name, "\n".join(problems)))
    return result(name, "pass", "%s deployed as the architecture says: %s, %s, %s"
                  % (count(len(mine), "service"), count(mounts, "store mount"), count(shared, "service link"), count(ports, "open port")))


def check_policy_owned(ctx):
    name = "policy-owned"
    owned = load(ctx.policy / "owned-paths.json")["paths"]
    hits = []
    for p in sorted(ctx.tree.rglob("*")):
        rel = p.relative_to(ctx.tree).as_posix()
        if p.is_file() and any(fnmatch.fnmatch(rel, pat) for pat in owned):
            hits.append("%s belongs to the policy repo and cannot live in a service repo" % rel)
    if hits:
        return result(name, "fail", hits[0], hits)
    return result(name, "pass", "no policy-owned files in this repo")


def check_unit_tests(ctx):
    name = "unit-tests"
    if not (ctx.tree / "go.mod").exists():
        return None
    rc, out, err = run_tool("go", ["go", "test", "./..."], ctx.work, "tree")
    log = ctx.log(name, out + err)
    if rc == 127:
        return result(name, "error", "go is not available", log=log)
    if rc:
        bad = [l.strip() for l in (out + err).splitlines() if l.startswith(("--- FAIL", "FAIL", "#")) or ".go:" in l]
        return result(name, "fail", bad[0] if bad else "go test exited %d" % rc, bad, log)
    return result(name, "pass", "%d packages pass go test" % len([l for l in out.splitlines() if l.startswith("ok")]), log=log)


def tla_value(v):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, dict):
        return "(" + " @@ ".join("%s :> %s" % (k, tla_value(x)) for k, x in sorted(v.items())) + ")"
    if isinstance(v, list):
        return "{" + ", ".join(sorted(v)) + "}"
    return json.dumps(v)


def check_trace(ctx, proof):
    """Run the real code through a policy-owned schedule and check each step is one the spec allows."""
    name = "trace:%s" % proof["id"]
    t = proof["trace"]
    tag = proof["id"]
    tt = ctx.work / ("trace-tree-" + tag)
    shutil.copytree(str(ctx.tree), str(tt))
    pkg = tt / t["package"]
    if not pkg.is_dir():
        return result(name, "fail", "package %s is missing, so the code cannot be traced" % t["package"])
    shutil.copy(str(ctx.policy / t["harness"]), str(pkg / Path(t["harness"]).name))
    out_rel = "../" * (len(Path(t["package"]).parts) + 1) + "trace-%s.json" % tag
    rc, out, err = run_tool("go", ["sh", "-c", "TRACE_OUT=%s go test ./%s -run %s -count=1" % (out_rel, t["package"], t["test"])],
                            ctx.work, "trace-tree-" + tag)
    text = out + err
    if rc == 127:
        return result(name, "error", "go is not available", log=ctx.log(name, text))
    if rc or not (ctx.work / ("trace-%s.json" % tag)).exists():
        bad = [l.strip() for l in text.splitlines() if ".go:" in l or l.startswith("--- FAIL")]
        return result(name, "fail", "the policy harness could not drive the code: %s" % (bad[0] if bad else "go test exited %d" % rc), bad, ctx.log(name, text))
    trace = load(ctx.work / ("trace-%s.json" % tag))
    spec, variables = t["spec"], t["variables"]
    build = ctx.work / ("trace-build-" + tag)
    build.mkdir(exist_ok=True)
    shutil.copy(str(ctx.tree / "tla" / (spec + ".tla")), str(build))
    steps = trace["steps"]
    rows = ",\n  ".join("[" + ", ".join("%s |-> %s" % (v, tla_value(st[v])) for v in variables) + "]" for st in steps)
    module = ["---- MODULE %sTrace ----" % spec, "EXTENDS %s, Naturals, Sequences, TLC" % spec, "CONSTANTS %s" % ", ".join(trace["points"]),
              "VARIABLE i", "Trace == <<\n  %s >>" % rows,
              "TraceInit == i = 1 /\\ Init /\\ " + " /\\ ".join("%s = Trace[1].%s" % (v, v) for v in variables),
              "TraceNext == /\\ i < Len(Trace) /\\ i' = i + 1 /\\ Next\n             /\\ "
              + " /\\ ".join("%s' = Trace[i'].%s" % (v, v) for v in variables),
              "TraceSpec == TraceInit /\\ [][TraceNext]_<<vars, i>>", "NotFinished == i < Len(Trace)", "===="]
    (build / (spec + "Trace.tla")).write_text("\n".join(module) + "\n")
    consts = ["  %s = %s" % (p, p) for p in trace["points"]] + ["  Points = {%s}" % ", ".join(trace["points"])]
    consts += ["  %s = %s" % (k, v) for k, v in sorted(trace.get("constants", {}).items())]
    (build / (spec + "Trace.cfg")).write_text("SPECIFICATION TraceSpec\nCONSTANTS\n%s\nINVARIANT NotFinished\n" % "\n".join(consts))
    rc, out2, err2 = run_tool("tla", ["tlc", "-deadlock", "-config", spec + "Trace.cfg", spec + "Trace.tla"], ctx.work, "trace-build-" + tag)
    log = ctx.log(name, text + out2 + err2)
    if rc == 12 and "Invariant NotFinished is violated" in out2:
        return result(name, "pass", "the code's %d recorded steps are all allowed by %s.tla" % (len(steps) - 1, spec), log=log)
    if rc == 0:
        m = re.search(r"(\d+) distinct states? found", out2)
        reached = int(m.group(1)) if m else 0
        step = steps[reached] if reached < len(steps) else steps[-1]
        done = " > ".join(st["action"] for st in steps[1:reached]) or "start"
        return result(name, "fail", "the code did something %s.tla does not allow at step %d (%s). Allowed so far: %s"
                      % (spec, reached, step["action"], done), log=log)
    if rc == 127 or "Unable to access jarfile" in err2:
        return result(name, "error", "TLC is not available", log=log)
    first = next((l for l in (out2 + err2).splitlines() if "rror" in l), "TLC exited %d" % rc)
    return result(name, "error", "could not check the trace: %s" % first.strip()[:160], log=log)


def lean_str(s):
    return json.dumps(s)


def generate_flows(ctx, build):
    """Write Flows.lean from flows.json. Returns plain-language hints for anything P6 will reject."""
    flows = load(ctx.tree / "flows.json")
    approved = load(ctx.policy / "lowering.json")["approved"]
    limit = ctx.rank(ctx.classes["max_log_class"])
    rank = lambda ref: ctx.rank(ctx.class_of(ref)) if ctx.class_of(ref) in ctx.classes["order"] else 99
    hints, ders, logs = [], [], []
    for d in flows.get("derivations", []):
        target, source, ok = rank(d["column"]), max([rank(s) for s in d.get("from", [])] or [0]), d.get("via") in approved
        ders.append("  { column := %s, targetRank := %d, sourceRank := %d, approved := %s }" % (lean_str(d["column"]), target, source, "true" if ok else "false"))
        if source > target and not ok:
            hints.append("%s is lowered by '%s', which is not an approved lowering function" % (d["column"], d.get("via")))
    for f in flows.get("logs", []):
        r = rank(f["column"]) if f.get("column") else 0
        logs.append("  { field := %s, rank := %d }" % (lean_str(f["field"]), r))
        if r > limit:
            hints.append("log field %s carries %s (%s); logs allow up to %s" % (f["field"], f["column"], ctx.class_of(f["column"]), ctx.classes["max_log_class"]))
    (build / "Flows.lean").write_text(
        "-- Generated by the gate from flows.json and the data classifications. Do not edit.\nnamespace Flows\n\n"
        "structure Derivation where\n  column : String\n  targetRank : Nat\n  sourceRank : Nat\n  approved : Bool\n\n"
        "def derivations : List Derivation := [\n%s]\n\n"
        "structure LogField where\n  field : String\n  rank : Nat\n\n"
        "def logFields : List LogField := [\n%s]\n\ndef maxLogRank : Nat := %d\n\nend Flows\n" % (",\n".join(ders), ",\n".join(logs), limit))
    return hints


def generate_schema(ctx, build):
    """Write Schema.lean from schema.graphql and schema-sources.json. Returns hints for anything P7 will reject."""
    text = (ctx.tree / "schema.graphql").read_text()
    sources = load(ctx.tree / "schema-sources.json")
    order = [c.upper() for c in ctx.classes["order"]]
    types = {}
    for m in re.finditer(r"^type (\w+) \{(.*?)^\}", text, re.S | re.M):
        rows = []
        for line in m.group(2).splitlines():
            fm = re.match(r"\s*(\w+)(?:\([^)]*\))?:\s*\[?(\w+)", line)
            if fm:
                dm = re.search(r"@sensitivity\(class:\s*(\w+)\)", line)
                rows.append((fm.group(1), fm.group(2), order.index(dm.group(1)) if dm and dm.group(1) in order else None))
        types[m.group(1)] = rows
    def source_rank(t, f):
        ref = sources.get("%s.%s" % (t, f))
        c = ctx.class_of(ref) if ref else None
        return ctx.rank(c) if c in ctx.classes["order"] else 99
    hints, fields, shapes = [], [], []
    for t, rows in types.items():
        for f, ftype, declared in rows:
            name = "%s.%s" % (t, f)
            if ftype in types:
                top = max([source_rank(ftype, x) for x, xt, _ in types[ftype] if xt not in types] or [0])
                shapes.append("  { name := %s, labelled := %s, declared := %d, maxField := %d }" % (lean_str(name), "true" if declared is not None else "false", declared or 0, top))
                if declared is None:
                    hints.append("%s has no @sensitivity directive" % name)
                elif top > declared:
                    hints.append("%s is labelled %s but returns %s, which holds %s data" % (name, order[declared], ftype, order[top] if top < 99 else "unclassified"))
            else:
                src = source_rank(t, f)
                fields.append("  { name := %s, labelled := %s, declared := %d, source := %d }" % (lean_str(name), "true" if declared is not None else "false", declared or 0, src))
                if src == 99:
                    hints.append("%s has no classified source column in schema-sources.json" % name)
                elif declared is None:
                    hints.append("%s has no @sensitivity directive; its source column is %s" % (name, order[src]))
                elif declared != src:
                    hints.append("%s is labelled %s but its source column is %s" % (name, order[declared], order[src]))
    (build / "Schema.lean").write_text(
        "-- Generated by the gate from schema.graphql and schema-sources.json. Do not edit.\nnamespace Schema\n\n"
        "structure Field where\n  name : String\n  labelled : Bool\n  declared : Nat\n  source : Nat\n\n"
        "def fields : List Field := [\n%s]\n\n"
        "structure Shape where\n  name : String\n  labelled : Bool\n  declared : Nat\n  maxField : Nat\n\n"
        "def shapes : List Shape := [\n%s]\n\nend Schema\n" % (",\n".join(fields), ",\n".join(shapes)))
    return hints


def check_model(ctx, proof):
    """Evaluate the Lean model on policy-chosen inputs and check the Go function gives the same answers."""
    name, m, tag = "model:%s" % proof["id"], proof["model"], proof["id"]
    build = ctx.work / "lean-build"
    build.mkdir(exist_ok=True)
    for f in (ctx.policy / "lean" / ctx.service).iterdir():
        shutil.copy(str(f), str(build))
    if (ctx.tree / "lean").is_dir():
        for f in (ctx.tree / "lean").glob("*.lean"):
            shutil.copy(str(f), str(build))
    rc, out, err = run_tool("lean", ["sh", "-c", "lake build %s >/dev/null 2>&1; lake env lean %s" % (m["module"], m["vectors"])], ctx.work, "lean-build")
    if rc == 127:
        return result(name, "error", "lake is not available", log=ctx.log(name, out + err))
    vectors = [l for l in out.splitlines() if l.strip()]
    if rc or not vectors:
        first = next((l.strip() for l in (out + err).splitlines() if "error" in l), "lean exited %d" % rc)
        return result(name, "fail", "the model %s.lean could not be evaluated: %s" % (m["module"], first[:160]), log=ctx.log(name, out + err))
    (ctx.work / ("model-%s.txt" % tag)).write_text("\n".join(vectors) + "\n")
    mt = ctx.work / ("model-tree-" + tag)
    shutil.copytree(str(ctx.tree), str(mt))
    pkg = mt / m["package"]
    if not pkg.is_dir():
        return result(name, "fail", "package %s is missing, so the code cannot be compared with the model" % m["package"])
    shutil.copy(str(ctx.policy / m["harness"]), str(pkg / Path(m["harness"]).name))
    rel = "../" * (len(Path(m["package"]).parts) + 1) + "model-%s.txt" % tag
    rc, out2, err2 = run_tool("go", ["sh", "-c", "MODEL_VECTORS=%s go test ./%s -run %s -count=1 -v" % (rel, m["package"], m["test"])],
                              ctx.work, "model-tree-" + tag)
    text = out2 + err2
    log = ctx.log(name, out + err + text)
    if rc == 127:
        return result(name, "error", "go is not available", log=log)
    bad = [l.split("MISMATCH", 1)[1].strip() for l in text.splitlines() if "MISMATCH" in l]
    if rc or bad:
        if not bad:
            bad = [l.strip() for l in text.splitlines() if ".go:" in l][:3] or ["go test exited %d" % rc]
        return result(name, "fail", "the code disagrees with %s.lean. %s" % (m["module"], bad[0]), [""] + bad[1:6], log)
    cases = re.search(r"CASES (\d+)", text)
    return result(name, "pass", "the code agrees with %s.lean on %s cases" % (m["module"], cases.group(1) if cases else len(vectors)), log=log)


def proof_tla(ctx, proof):
    name = "proof:%s" % proof["id"]
    build = ctx.work / "tla-build"
    build.mkdir(exist_ok=True)
    for f in (ctx.tree / "tla").glob("*.tla"):
        shutil.copy(str(f), str(build))
    for f in (ctx.policy / "tla" / ctx.service).iterdir():
        shutil.copy(str(f), str(build))
    spec = proof["spec"]
    rc, out, err = run_tool("tla", ["tlc", "-deadlock", "-config", spec + ".cfg", spec + ".tla"], ctx.work, "tla-build")
    log = ctx.log(name, out + err)
    if rc == 0:
        states = next((l.strip() for l in reversed(out.splitlines()) if re.match(r"\d+ states generated", l.strip())), "")
        return result(name, "pass", "%s holds. %s" % (proof["title"], states), log=log)
    if rc == 127 or "Unable to access jarfile" in err or "ClassNotFound" in err:
        return result(name, "error", "TLC is not available", log=log)
    detail = [l.strip() for l in out.splitlines() if l.startswith("Error:") or re.match(r"State \d+:", l)]
    steps = [re.sub(r"State \d+: <?(\w+).*", r"\1", l) for l in detail if l.startswith("State")]
    first = next((l for l in detail if l.startswith("Error:")), "TLC exited %d" % rc)
    summary = first.replace("Error: ", "")
    if "Temporal properties were violated" in summary:
        summary = "%s does not hold." % proof["title"]
    if steps:
        summary += " Trace: " + " > ".join(steps).replace("Stuttering", "nothing further happens")
    return result(name, "fail", summary, [], log)


def proof_lean(ctx, proof):
    name = "proof:%s" % proof["id"]
    build = ctx.work / "lean-build"
    build.mkdir(exist_ok=True)
    for f in (ctx.policy / "lean" / ctx.service).iterdir():
        shutil.copy(str(f), str(build))
    if (ctx.tree / "lean").is_dir():
        for f in (ctx.tree / "lean").glob("*.lean"):
            shutil.copy(str(f), str(build))
    hints = []
    if proof.get("generate") == "flows":
        hints = generate_flows(ctx, build)
    elif proof.get("generate") == "schema":
        hints = generate_schema(ctx, build)
    rc, out, err = run_tool("lean", ["lake", "build", "--wfail", proof["target"]], ctx.work, "lean-build")
    text = out + err
    if rc == 127:
        return result(name, "error", "lake is not available", log=ctx.log(name, text))
    if rc:
        lines = [l.rstrip() for l in text.splitlines() if l.strip()]
        at = next((i for i, l in enumerate(lines) if re.search(r"(error|warning):", l)), None)
        first = lines[at].strip() if at is not None else "lake build exited %d" % rc
        noise = ("info:", "Some required", "- ", "\u2714")
        detail = [first] + [l.strip() for l in lines[at + 1:at + 9] if not l.strip().startswith(noise)] if at is not None else []
        if hints:
            return result(name, "fail", "%s does not hold. %s" % (proof["title"], hints[0]), [""] + hints[1:] + detail, ctx.log(name, text))
        return result(name, "fail", "%s does not hold. %s" % (proof["title"], first[:160]), detail, ctx.log(name, text))
    allowed = set(load(ctx.policy / "lean" / "axiom-allowlist.json")["axioms"])
    (build / "Axioms.lean").write_text("import %s\n%s\n" % (proof["target"], "\n".join("#print axioms %s" % t for t in proof["theorems"])))
    rc2, out2, err2 = run_tool("lean", ["lake", "env", "lean", "Axioms.lean"], ctx.work, "lean-build")
    log = ctx.log(name, text + out2 + err2)
    if rc2:
        return result(name, "error", "could not list axioms", log=log)
    used = set(re.findall(r"[A-Za-z_][\w.]*", " ".join(re.findall(r"depends on axioms: \[(.*?)\]", out2, re.S))))
    extra = sorted(used - allowed)
    if extra:
        return result(name, "fail", "proof uses axioms outside the allowlist: %s" % ", ".join(extra), log=log)
    n = len(proof["theorems"])
    return result(name, "pass", "%s. %d theorem%s proved" % (proof["title"], n, "" if n == 1 else "s"), log=log)


def run_service_gate(ctx):
    results = []
    touched = touched_class(ctx)
    for check in (check_datadict, check_flows, check_contracts, check_calm, check_oscal, check_deployment, check_policy_owned, check_unit_tests):
        try:
            r = check(ctx)
        except Exception as e:  # a broken input file is a failed check, not a crash
            r = result(check.__name__.replace("check_", "").replace("_", "-"), "error", "%s: %s" % (type(e).__name__, e))
        if r:
            results.append(r)
    for proof in load(ctx.policy / "proofs.json")["proofs"]:
        if proof["service"] not in (ctx.service, "*"):
            continue
        name = "proof:%s" % proof["id"]
        if proof["status"] != "complete":
            results.append(result(name, "planned", "%s (not written yet)" % proof["title"]))
        elif ctx.run_all or ctx.rank(touched) >= ctx.rank(proof["min_class"]):
            try:
                results.append(proof_tla(ctx, proof) if proof["tool"] == "tla" else proof_lean(ctx, proof))
            except Exception as e:
                results.append(result(name, "error", "%s: %s" % (type(e).__name__, e)))
            if proof.get("trace"):
                try:
                    results.append(check_trace(ctx, proof))
                except Exception as e:
                    results.append(result("trace:%s" % proof["id"], "error", "%s: %s" % (type(e).__name__, e)))
        else:
            results.append(result(name, "not-selected", "%s. Owed once this repo touches %s data; it touches %s"
                                  % (proof["title"], proof["min_class"], touched)))
        if proof.get("model") and proof["status"] == "complete":
            try:
                results.append(check_model(ctx, proof))
            except Exception as e:
                results.append(result("model:%s" % proof["id"], "error", "%s: %s" % (type(e).__name__, e)))
    return touched, results


def run_policy_gate(work, changed=None, message="", author=""):
    tree = Path(work) / "tree"
    results, bad = [], []
    for p in sorted(tree.rglob("*.json")):
        try:
            load(p)
        except Exception as e:
            bad.append("%s: %s" % (p.relative_to(tree), e))
    results.append(result("policy-files", "fail" if bad else "pass", bad[0] if bad else "all JSON files parse", bad))
    if changed is not None:
        rules = [c for c in changed if not c.lower().endswith(".md")]
        approvers = re.findall(r"^Approved-by: .*<([^>]+)>\s*$", message, re.M)
        if rules and not [a for a in approvers if a.lower() != author.lower()]:
            results.append(result("policy-change", "fail",
                                  "rule files changed without an Approved-by line from someone other than the author",
                                  ["changed: " + ", ".join(rules), "author: " + author]))
        else:
            results.append(result("policy-change", "pass", "%d rule files changed%s" % (len(rules), ", approved" if rules else "")))
    return results


def report(service, sha, touched, results, out=sys.stdout):
    failed = [r for r in results if r["status"] in ("fail", "error")]
    w = out.write
    w("\nGate for %s @ %s%s\n" % (service, sha[:7], "   (touches: %s)" % touched if touched else ""))
    label = {"pass": "PASS", "fail": "FAIL", "error": "ERROR", "not-selected": "SKIP", "planned": "TODO"}
    for r in results:
        w("  %-5s %-16s %s\n" % (label[r["status"]], r["check"], r["summary"]))
        if r["status"] in ("fail", "error"):
            for d in r["detail"][1:8]:
                w("        %-16s %s\n" % ("", d))
    if any(r["status"] == "error" for r in results):
        w("  A check could not run. Try make doctor.\n")
    w("Result: %s\n\n" % ("REJECTED (%d failed)" % len(failed) if failed else "ACCEPTED"))
    out.flush()
    return not failed


def save(service, work, results):
    last = STATE / "last" / service
    if last.exists():
        shutil.rmtree(str(last), ignore_errors=True)
    last.mkdir(parents=True, exist_ok=True)
    (last / "results.json").write_text(json.dumps(results, indent=2))
    logs = Path(work) / "results"
    if logs.exists():
        for f in logs.iterdir():
            shutil.copy(str(f), str(last))


def new_work(tag):
    d = STATE / "tmp" / ("%s-%d" % (tag, os.getpid()))
    if d.exists():
        shutil.rmtree(str(d), ignore_errors=True)
    d.mkdir(parents=True)
    return d


def add_policy_and_others(work, service):
    export_tree(remotes() / "policy.git", "main", work / "policy")
    for other in SERVICES:
        if other != service:
            export_tree(remotes() / (other + ".git"), "main", work / "others" / other)


# ---------------------------------------------------------------- commands

def cmd_hook(repo):
    ok = True
    for line in sys.stdin.read().splitlines():
        old, new, ref = line.split()
        if new == ZERO:
            continue
        work = new_work("push-" + repo)
        try:
            export_tree(os.environ.get("GIT_DIR", "."), new, work / "tree", env=dict(os.environ))
            if repo == "policy":
                base = old if old != ZERO else "main"
                changed = git(["diff", "--name-only", base, new], env=dict(os.environ), check=False).stdout.split()
                msg = git(["log", "-1", "--format=%B", new], env=dict(os.environ)).stdout
                author = git(["log", "-1", "--format=%ae", new], env=dict(os.environ)).stdout.strip()
                results, touched = run_policy_gate(work, changed, msg, author), None
            else:
                add_policy_and_others(work, repo)
                touched, results = run_service_gate(Ctx(work, repo, new, os.environ.get("LAB_ALL") == "1"))
            save(repo, work, results)
            ok = report(repo, new, touched, results) and ok
        finally:
            shutil.rmtree(str(work), ignore_errors=True)
    if not ok:
        print("Push refused. Logs: %s" % (STATE / "last" / repo))
    return 0 if ok else 1


def cmd_gate(repo, run_all):
    src = WORK / repo
    if not src.exists():
        raise SystemExit("%s does not exist. Run make setup first." % src)
    work = new_work("local-" + repo)
    try:
        files = git(["ls-files", "-co", "--exclude-standard", "-z"], cwd=str(src)).stdout.split("\0")
        for f in files:
            if f and (src / f).is_file():
                (work / "tree" / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(str(src / f), str(work / "tree" / f))
        sha = git(["rev-parse", "HEAD"], cwd=str(src)).stdout.strip()
        if repo == "policy":
            results, touched = run_policy_gate(work), None
        else:
            add_policy_and_others(work, repo)
            touched, results = run_service_gate(Ctx(work, repo, sha, run_all))
        save(repo, work, results)
        return 0 if report(repo, sha, touched, results) else 1
    finally:
        shutil.rmtree(str(work), ignore_errors=True)


def exercises():
    return load(LAB / "exercises" / "index.json")["exercises"]


def make_branch(ex):
    w = str(WORK / ex["repo"])
    git(["checkout", "-q", "main"], cwd=w)
    git(["branch", "-D", ex["branch"]], cwd=w, check=False)
    git(["checkout", "-q", "-b", ex["branch"], "main"], cwd=w)
    git(["apply", "-p2", "--index", str(LAB / "exercises" / ex["patch"])], cwd=w)
    git(["commit", "-q", "-m", "%s: %s" % (ex["id"], ex["title"])], cwd=w)
    git(["checkout", "-q", "main"], cwd=w)


def cmd_setup(force):
    if (remotes().exists() or WORK.exists()) and not force:
        raise SystemExit("The lab is already set up. Use make reset to rebuild it from the seeds.")
    for d in (remotes(), WORK):
        if d.exists():
            shutil.rmtree(str(d))
    remotes().mkdir(parents=True)
    WORK.mkdir(parents=True)
    ident = ["-c", "user.name=Lab Seed", "-c", "user.email=seed@lab.example"]
    for repo in REPOS:
        bare = remotes() / (repo + ".git")
        git(["init", "-q", "--bare", "--initial-branch=main", str(bare)])
        w = WORK / repo
        shutil.copytree(str(LAB / "seed" / repo), str(w))
        git(["init", "-q", "--initial-branch=main"], cwd=str(w))
        git(["config", "user.name", "Lab Learner"], cwd=str(w))
        git(["config", "user.email", "learner@lab.example"], cwd=str(w))
        git(["add", "-A"], cwd=str(w))
        git(ident + ["commit", "-q", "-m", "Seed"], cwd=str(w))
        git(["remote", "add", "origin", str(bare)], cwd=str(w))
        git(["push", "-q", "-u", "origin", "main"], cwd=str(w))
        hook = bare / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nLAB_STATE='%s' LAB_WORK='%s' exec python3 '%s' hook %s\n"
                        % (STATE, WORK, LAB / "gate" / "lab.py", repo))
        hook.chmod(0o755)
    for ex in exercises():
        make_branch(ex)
    print("Set up %d repos in %s with %d exercise branches. Runner: %s" % (len(REPOS), WORK, len(exercises()), runner()))
    return 0


def cmd_reset_exercise(num):
    todo = [e for e in exercises() if e["id"].lstrip("E").rstrip("ab") == str(num)]
    if not todo:
        raise SystemExit("No exercise %s" % num)
    for ex in todo:
        git(["push", "-q", "origin", "--delete", ex["branch"]], cwd=str(WORK / ex["repo"]), check=False)
        make_branch(ex)
        print("Reset %s (%s, branch %s)" % (ex["id"], ex["repo"], ex["branch"]))
    return 0


def cmd_selftest():
    global STATE, WORK
    base = STATE / "selftest"
    if base.exists():
        shutil.rmtree(str(base))
    STATE, WORK = base / "state", base / "work"
    cmd_setup(True)
    rows, ok = [], True
    env = dict(clean_env(), LAB_RUNNER=runner())
    for svc in SERVICES:
        work = new_work("selftest-" + svc)
        export_tree(remotes() / (svc + ".git"), "main", work / "tree")
        add_policy_and_others(work, svc)
        _, results = run_service_gate(Ctx(work, svc, "0" * 40, True))
        failed = sorted(r["check"] for r in results if r["status"] in ("fail", "error"))
        shutil.rmtree(str(work), ignore_errors=True)
        rows.append(("main of %s, every proof" % svc, [], failed))
    for ex in exercises():
        r = subprocess.run(["git", "push", "origin", ex["branch"]], cwd=str(WORK / ex["repo"]), env=env, capture_output=True, text=True)
        failed = sorted(set(re.findall(r"remote:\s+(?:FAIL|ERROR)\s+(\S+)", r.stderr)))
        if (r.returncode != 0) != bool(ex["expect_fail"]):
            failed.append("push exit %d" % r.returncode)
        rows.append(("%s push of %s to %s" % (ex["id"], ex["branch"], ex["repo"]), sorted(ex["expect_fail"]), failed))
    print("\nSelf-test (%s runner)" % runner())
    for label, want, got in rows:
        good = want == got
        ok = ok and good
        print("  %-4s %-40s rejected by: %-22s %s" % ("PASS" if good else "FAIL", label, ", ".join(got) or "nothing",
                                                    "" if good else "(expected: %s)" % (", ".join(want) or "nothing")))
    print("Self-test %s\n" % ("passed" if ok else "FAILED"))
    shutil.rmtree(str(base), ignore_errors=True)
    return 0 if ok else 1


def cmd_doctor():
    print("Runner: %s" % runner())
    work = new_work("doctor")
    probes = [("py", ["data-dict", "--version"]), ("py", ["trestle", "version"]), ("calm", ["calm", "--version"]),
              ("tla", ["tlc", "-h"]), ("lean", ["lake", "--version"]), ("go", ["go", "version"])]
    ok = True
    for image, argv in probes:
        rc, out, err = run_tool(image, argv, work)
        text = (out + err).strip().splitlines()
        good = rc != 127 and "not found" not in (out + err) and "Unable to access" not in (out + err) and "Unable to find image" not in err
        ok = ok and good
        print("  %-4s %-10s %s" % ("ok" if good else "MISS", argv[0], text[0][:90] if text else ""))
    shutil.rmtree(str(work), ignore_errors=True)
    if not ok:
        print("Build the images with make images, or install the tools and set LAB_RUNNER=native.")
    return 0 if ok else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "setup":
        return cmd_setup("--force" in argv)
    if cmd == "hook":
        return cmd_hook(argv[2])
    if cmd == "gate":
        return cmd_gate(argv[2], "--all" in argv)
    if cmd == "reset-exercise":
        return cmd_reset_exercise(argv[2])
    if cmd == "selftest":
        return cmd_selftest()
    if cmd == "doctor":
        return cmd_doctor()
    print("usage: lab.py setup [--force] | gate <repo> [--all] | reset-exercise <n> | selftest | doctor")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
