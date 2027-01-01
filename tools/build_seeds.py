#!/usr/bin/env python3
"""Maintainer tool: regenerates seed/ artifacts and exercises/ patches from one model.

Hand-written seed files (Go code, TLA+, Lean, READMEs) live in tools/static/ and are copied in.
Run from the lab root: python3 tools/build_seeds.py
"""
import json
import shutil
import sys
import subprocess
import uuid
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent
SEED = LAB / "seed"
STATIC = LAB / "tools" / "static"
URL = "https://policy.lab.example/calm/"
NOW = "2026-12-30T00:00:00+00:00"


def u(s):
    return str(uuid.UUID(bytes=uuid.uuid5(uuid.NAMESPACE_URL, s).bytes, version=4))


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2) + "\n")


def sc8():
    return {"description": "Transmission confidentiality and integrity",
            "requirements": [{"requirement-url": URL + "sc-8.requirement.json",
                              "config": {"oscal-control-id": "sc-8", "min-tls-version": "1.3", "force-tls": True}}]}


def ac3(ids):
    return {"description": "Access enforcement",
            "requirements": [{"requirement-url": URL + "ac-3.requirement.json",
                              "config": {"oscal-control-id": "ac-3", "allowed-identities": ids}}]}


def rel(rid, src, dst, desc, cols, ids=None):
    return {"id": rid, "src": src, "dst": dst, "desc": desc, "cols": cols, "ids": ids}


# Whether a service reads or writes each store it is connected to. The deployment check holds mounts to this.
ACCESS = {"ingest-enqueues-points": "write", "queue-triggers-processor": "write", "processor-writes-raw": "write", "processor-writes-facts": "write",
          "prediction-reads-facts": "read", "prediction-reads-vehicles": "write", "fetcher-writes-recalls": "write", "sharing-reads-history": "write",
          "gateway-reads-accounts": "read", "gateway-reads-facts": "read", "seeder-writes-accounts": "write"}


def flow(rid, cols):
    return dict({"relationship": rid, "columns": cols}, **({"access": ACCESS[rid]} if rid in ACCESS else {}))


def col(name, typ, cls, **kw):
    return dict(name=name, type=typ, cls=cls, **kw)


GPS = ["gps_points.point_id", "gps_points.driver_id", "gps_points.lat", "gps_points.lon", "gps_points.recorded_at"]
FACTS = ["trip_facts.trip_id", "trip_facts.driver_id", "trip_facts.distance_km", "trip_facts.duration_min",
         "trip_facts.road_type", "trip_facts.climate_zone", "trip_facts.start_cell", "trip_facts.business"]

MODEL = {
    "trips": {
        "title": "Trips", "about": "Ingests GPS points and turns them into trips.",
        "nodes": [("driver-app", "actor", "Driver app", "The driver's phone"),
                  ("ingest-api", "service", "Ingest API", "Internet-facing API that accepts GPS points"),
                  ("ingest-queue", "queue", "Ingest queue", "Holds raw GPS points until they are processed"),
                  ("trip-processor", "function", "Trip processor", "Started once per queue event"),
                  ("trip-processor-role", "workload-identity", "Trip processor role", "The only identity that reads raw points"),
                  ("raw-points-store", "database", "Raw points store", "Precise location. One reader"),
                  ("trip-facts-store", "database", "Trip facts store", "Distance, duration and coarse location")],
        "rels": [rel("driver-sends-points", "driver-app", "ingest-api", "The app uploads GPS points", GPS, ["driver-session"]),
                 rel("ingest-enqueues-points", "ingest-api", "ingest-queue", "The API queues each point", GPS, ["ingest-api-role"]),
                 rel("queue-triggers-processor", "ingest-queue", "trip-processor", "Each queued point starts the function", GPS, ["trip-processor-role"]),
                 rel("processor-writes-raw", "trip-processor", "raw-points-store", "The function stores the raw point", GPS, ["trip-processor-role"]),
                 rel("processor-writes-facts", "trip-processor", "trip-facts-store", "The function stores trip facts", FACTS),
                 rel("processor-assumes-role", "trip-processor", "trip-processor-role", "The function runs as its role", [])],
        "tables": [("gps_points", "Each row is one GPS point reported by a driver's phone. All points are kept until the driver deletes them.",
                    [col("point_id", "string", "low", examples=["p-000001", "p-000002"], pk=True),
                     col("driver_id", "string", "moderate", examples=["d-01", "d-02"]),
                     col("lat", "number(quantity)", "highest", units="degrees", range=[-90, 90]),
                     col("lon", "number(quantity)", "highest", units="degrees", range=[-180, 180]),
                     col("recorded_at", "datetime", "moderate", range=["2026-01-01T00:00:00Z", "2026-12-31T23:59:59Z"])]),
                   ("trip_facts", "Each row is one finished trip. Holds no precise location.",
                    [col("trip_id", "string", "low", examples=["t-0001", "t-0002"], pk=True),
                     col("driver_id", "string", "moderate", examples=["d-01", "d-02"]),
                     col("distance_km", "number(quantity)", "low", units="km", range=[0, 2000]),
                     col("duration_min", "number(quantity)", "low", units="minutes", range=[0, 1440]),
                     col("road_type", "enum", "low", values=["city", "highway", "mixed"]),
                     col("climate_zone", "enum", "low", values=["cold", "temperate", "hot"]),
                     col("start_cell", "string", "moderate", examples=["c-3391-11742", "c-3402-11810"]),
                     col("business", "boolean", "low")])],
        "derivations": [{"column": "trip_facts.distance_km", "from": ["gps_points.lat", "gps_points.lon"], "via": "summarize"},
                        {"column": "trip_facts.duration_min", "from": ["gps_points.recorded_at"], "via": "summarize"},
                        {"column": "trip_facts.road_type", "from": ["gps_points.lat", "gps_points.lon"], "via": "summarize"},
                        {"column": "trip_facts.climate_zone", "from": ["gps_points.lat", "gps_points.lon"], "via": "summarize"},
                        {"column": "trip_facts.start_cell", "from": ["gps_points.lat", "gps_points.lon"], "via": "coarsen"}],
        "logs": [{"field": "point_id", "column": "gps_points.point_id"}, {"field": "trip_id", "column": "trip_facts.trip_id"},
                 {"field": "event", "column": None}],
    },
    "prediction": {
        "title": "Prediction", "about": "Estimates failure risk from trip facts, vehicle history and public recall data.",
        "nodes": [("prediction-service", "service", "Prediction service", "Scores failure risk per component"),
                  ("prediction-role", "workload-identity", "Prediction role", "The identity the service runs as"),
                  ("recall-fetcher", "scheduled-job", "Recall fetcher", "Nightly job that pulls public recall data"),
                  ("recall-source", "system", "Public recall source", "Public year-make-model recall data"),
                  ("vehicles-store", "database", "Vehicles store", "Vehicles, recalls and risk scores"),
                  ("trip-facts-store", "database", "Trip facts store", "Owned by the trips repo")],
        "rels": [rel("prediction-reads-facts", "prediction-service", "trip-facts-store", "Reads trip facts",
                     ["trips:trip_facts.trip_id", "trips:trip_facts.distance_km", "trips:trip_facts.road_type", "trips:trip_facts.climate_zone"]),
                 rel("prediction-reads-vehicles", "prediction-service", "vehicles-store", "Reads vehicles and writes risk scores",
                     ["vehicles.vehicle_id", "vehicles.vin", "vehicles.make", "vehicles.model", "vehicles.model_year", "vehicles.odometer_km",
                      "risk_scores.vehicle_id", "risk_scores.component", "risk_scores.risk"], ["prediction-role"]),
                 rel("fetcher-pulls-recalls", "recall-fetcher", "recall-source", "Pulls public recall data",
                     ["recalls.recall_id", "recalls.make", "recalls.model", "recalls.model_year", "recalls.component"]),
                 rel("fetcher-writes-recalls", "recall-fetcher", "vehicles-store", "Stores recall data",
                     ["recalls.recall_id", "recalls.make", "recalls.model", "recalls.model_year", "recalls.component"]),
                 rel("prediction-assumes-role", "prediction-service", "prediction-role", "The service runs as its role", [])],
        "tables": [("vehicles", "Each row is one vehicle a driver has registered.",
                    [col("vehicle_id", "string", "low", examples=["v-001", "v-002"], pk=True),
                     col("vin", "string", "high", examples=["1LABEXAMPLE000001", "1LABEXAMPLE000002"]),
                     col("make", "string", "low", examples=["Example Motors", "Sample Auto"]),
                     col("model", "string", "low", examples=["Roadster", "Hauler"]),
                     col("model_year", "number(ordinal)", "low", range=[1990, 2027]),
                     col("odometer_km", "number(quantity)", "low", units="km", range=[0, 600000])]),
                   ("recalls", "Each row is one public recall for a year, make and model.",
                    [col("recall_id", "string", "public", examples=["r-2026-001", "r-2026-002"], pk=True),
                     col("make", "string", "public", examples=["Example Motors", "Sample Auto"]),
                     col("model", "string", "public", examples=["Roadster", "Hauler"]),
                     col("model_year", "number(ordinal)", "public", range=[1990, 2027]),
                     col("component", "enum", "public", values=["brakes", "battery", "tires", "suspension"])]),
                   ("risk_scores", "Each row is the current failure risk for one component of one vehicle.",
                    [col("vehicle_id", "string", "low", examples=["v-001", "v-002"]),
                     col("component", "enum", "low", values=["brakes", "battery", "tires", "suspension"]),
                     col("risk", "number(quantity)", "low", units="probability", range=[0, 1])])],
        "derivations": [{"column": "risk_scores.risk", "from": ["vehicles.odometer_km", "trips:trip_facts.distance_km"], "via": "score"}],
        "logs": [{"field": "vehicle_id", "column": "vehicles.vehicle_id"}, {"field": "event", "column": None}],
    },
    "sharing": {
        "title": "Sharing", "about": "Lets a driver share service history with a mechanic through a link.",
        "nodes": [("mechanic", "actor", "Mechanic", "Opens a share link"),
                  ("sharing-function", "function", "Sharing function", "Started once per link request"),
                  ("sharing-role", "workload-identity", "Sharing role", "The identity the function runs as"),
                  ("service-history-store", "database", "Service history store", "Share links and service records")],
        "rels": [rel("mechanic-opens-link", "mechanic", "sharing-function", "The mechanic opens a share link",
                     ["share_links.token", "service_records.performed_on", "service_records.description", "service_records.odometer_km"], ["share-link-token"]),
                 rel("sharing-reads-history", "sharing-function", "service-history-store", "Reads the link and the service records",
                     ["share_links.link_id", "share_links.token", "share_links.vehicle_id", "share_links.driver_id", "share_links.expires_at",
                      "service_records.record_id", "service_records.vehicle_id", "service_records.performed_on",
                      "service_records.description", "service_records.odometer_km"], ["sharing-role"]),
                 rel("sharing-assumes-role", "sharing-function", "sharing-role", "The function runs as its role", [])],
        "tables": [("share_links", "Each row is one share link a driver created for a mechanic.",
                    [col("link_id", "string", "low", examples=["l-001", "l-002"], pk=True),
                     col("token", "string", "high", examples=["example-token-1", "example-token-2"]),
                     col("vehicle_id", "string", "low", examples=["v-001", "v-002"]),
                     col("driver_id", "string", "moderate", examples=["d-01", "d-02"]),
                     col("expires_at", "datetime", "low", range=["2026-01-01T00:00:00Z", "2027-12-31T23:59:59Z"])]),
                   ("service_records", "Each row is one maintenance visit.",
                    [col("record_id", "string", "low", examples=["s-001", "s-002"], pk=True),
                     col("vehicle_id", "string", "low", examples=["v-001", "v-002"]),
                     col("performed_on", "date", "low", range=["2020-01-01", "2026-12-31"]),
                     col("description", "string", "moderate", examples=["Brake pads replaced", "Tire rotation"]),
                     col("odometer_km", "number(quantity)", "low", units="km", range=[0, 600000])])],
        "derivations": [],
        "logs": [{"field": "link_id", "column": "share_links.link_id"}, {"field": "event", "column": None}],
    },
    "gateway": {
        "title": "Gateway", "about": "Serves the web app and the GraphQL API.",
        "nodes": [("driver", "actor", "Driver", "Uses the web app"),
                  ("web-gateway", "service", "Web gateway", "Internet-facing web app and GraphQL API"),
                  ("gateway-role", "workload-identity", "Gateway role", "The identity the gateway runs as"),
                  ("accounts-store", "database", "Accounts store", "Driver accounts and preferences"),
                  ("accounts-seeder", "scheduled-job", "Accounts seeder", "Loads the demo accounts. Lab only"),
                  ("prediction-service", "service", "Prediction service", "Owned by the prediction repo"),
                  ("sharing-function", "function", "Sharing function", "Owned by the sharing repo"),
                  ("trip-facts-store", "database", "Trip facts store", "Owned by the trips repo")],
        "rels": [rel("driver-uses-gateway", "driver", "web-gateway", "The driver signs in and uses the app",
                     ["accounts.email", "accounts.display_name", "preferences.units", "sharing:share_links.token"], ["driver-session"]),
                 rel("gateway-reads-accounts", "web-gateway", "accounts-store", "Reads accounts and preferences",
                     ["accounts.account_id", "accounts.email", "accounts.display_name", "accounts.vehicle_id", "accounts.created_at",
                      "preferences.account_id", "preferences.units"], ["gateway-role"]),
                 rel("seeder-writes-accounts", "accounts-seeder", "accounts-store", "Loads the demo accounts",
                     ["accounts.account_id", "accounts.email", "accounts.display_name", "accounts.vehicle_id"], ["accounts-seeder"]),
                 rel("gateway-calls-prediction", "web-gateway", "prediction-service", "Asks for risk scores",
                     ["prediction:risk_scores.vehicle_id", "prediction:risk_scores.component", "prediction:risk_scores.risk"]),
                 rel("gateway-calls-sharing", "web-gateway", "sharing-function", "Creates share links",
                     ["sharing:share_links.link_id", "sharing:share_links.vehicle_id", "sharing:share_links.driver_id", "sharing:share_links.expires_at",
                      "sharing:share_links.token"], ["gateway-role"]),
                 rel("gateway-reads-facts", "web-gateway", "trip-facts-store", "Reads trips for the trip list",
                     ["trips:trip_facts.trip_id", "trips:trip_facts.driver_id", "trips:trip_facts.distance_km", "trips:trip_facts.duration_min",
                      "trips:trip_facts.road_type", "trips:trip_facts.business"]),
                 rel("gateway-assumes-role", "web-gateway", "gateway-role", "The gateway runs as its role", [])],
        "tables": [("accounts", "Each row is one driver account.",
                    [col("account_id", "string", "low", examples=["a-001", "a-002"], pk=True),
                     col("email", "string", "high", examples=["driver1@lab.example", "driver2@lab.example"]),
                     col("display_name", "string", "moderate", examples=["Driver One", "Driver Two"]),
                     col("vehicle_id", "string", "low", examples=["v-001", "v-002"]),
                     col("created_at", "datetime", "low", range=["2026-01-01T00:00:00Z", "2026-12-31T23:59:59Z"])]),
                   ("preferences", "Each row holds one account's display preferences.",
                    [col("account_id", "string", "low", examples=["a-001", "a-002"]),
                     col("units", "enum", "low", values=["km", "mi"])])],
        "derivations": [],
        "logs": [{"field": "account_id", "column": "accounts.account_id"}, {"field": "event", "column": None}],
    },
}

ORDER = ["public", "low", "moderate", "high", "highest"]
SQL = {"string": "TEXT", "number(quantity)": "REAL", "number(ordinal)": "INTEGER", "datetime": "TIMESTAMP", "date": "DATE",
       "enum": "TEXT", "boolean": "BOOLEAN"}


def architecture(m):
    rels = []
    for r in m["rels"]:
        controls = {"sc-8": sc8()}
        if r["ids"]:
            controls["ac-3"] = ac3(r["ids"])
        rels.append({"unique-id": r["id"], "description": r["desc"],
                     "relationship-type": {"connects": {"source": {"node": r["src"]}, "destination": {"node": r["dst"]}}},
                     "protocol": "TLS", "controls": controls})
    return {"$schema": "https://calm.finos.org/release/1.2/meta/calm.json",
            "nodes": [{"unique-id": i, "node-type": t, "name": n, "description": d} for i, t, n, d in m["nodes"]],
            "relationships": rels}


def deployment(m):
    conns = {}
    for r in m["rels"]:
        conns[r["id"]] = {"tls": {"min_version": "1.3", "forced": True}}
        if r["ids"]:
            conns[r["id"]]["identities"] = r["ids"]
    return {"connections": conns}


def data_dict(name, m):
    out = ["$version: 0.1.0", "$learn_more: https://data-dict.tidyverse.org/", "name: %s" % name,
           "description: %s" % json.dumps(m["about"] + " All data in this lab is synthetic."), "tables:"]
    for t, desc, cols in m["tables"]:
        out += ["  - name: %s" % t, "    description: %s" % json.dumps(desc), "    columns:"]
        for c in cols:
            out += ["      - name: %s" % c["name"], "        type: %s" % c["type"]]
            if c.get("pk"):
                out.append("        constraints: [primary_key]")
            for k in ("units",):
                if k in c:
                    out.append("        %s: %s" % (k, json.dumps(c[k])))
            for k in ("range", "values", "examples"):
                if k in c:
                    out.append("        %s: %s" % (k, json.dumps(c[k])))
            if ORDER.index(c["cls"]) >= ORDER.index("high"):
                out.append("        display: restricted")
    return "\n".join(out) + "\n"


def schema_sql(m):
    out = []
    for t, _, cols in m["tables"]:
        rows = ["  %s %s%s" % (c["name"], SQL[c["type"]], " PRIMARY KEY" if c.get("pk") else "") for c in cols]
        out.append("CREATE TABLE %s (\n%s\n);\n" % (t, ",\n".join(rows)))
    return "\n".join(out)


def component_definition(name, m):
    used = ["sc-8"] + (["ac-3"] if any(r["ids"] for r in m["rels"]) else [])
    text = {"sc-8": "Every connection uses TLS 1.3 and refuses plaintext.",
            "ac-3": "Each sensitive connection accepts one named identity."}
    return {"component-definition": {
        "uuid": u(name + "cd"),
        "metadata": {"title": "%s components" % name, "last-modified": NOW, "version": "1.0.0", "oscal-version": "1.2.1"},
        "components": [{"uuid": u(name + "c"), "type": "service", "title": name, "description": m["about"],
                        "control-implementations": [{"uuid": u(name + "ci"), "source": "https://policy.lab.example/oscal/profile.json",
                                                     "description": "Lab profile",
                                                     "implemented-requirements": [{"uuid": u(name + c), "control-id": c, "description": text[c]} for c in used]}]}]}}


CONTRACTS = {"trips": [("trip-facts", "trip_facts")], "prediction": [("risk-scores", "risk_scores")], "sharing": [("share-links", "share_links")]}
HIDDEN = {"share_links.token"}
CONSUMES = {"prediction": {"trips:trip-facts": ["trip_id", "distance_km", "road_type", "climate_zone"]},
            "sharing": {},
            "gateway": {"trips:trip-facts": ["trip_id", "driver_id", "distance_km", "duration_min", "road_type", "business"],
                        "prediction:risk-scores": ["vehicle_id", "component", "risk"],
                        "sharing:share-links": ["link_id", "vehicle_id", "expires_at"]}}
JSON_TYPE = {"string": "string", "number(quantity)": "number", "number(ordinal)": "integer", "datetime": "string", "date": "string",
             "enum": "string", "boolean": "boolean"}


def build_contracts(name, m):
    d = SEED / name
    tables = {t: cols for t, _, cols in m["tables"]}
    for cname, table in CONTRACTS.get(name, []):
        dump(d / "contracts" / (cname + ".json"), {
            "name": cname, "version": 1, "description": "What other repos may read from %s." % table,
            "fields": {c["name"]: {"type": JSON_TYPE[c["type"]], "column": "%s.%s" % (table, c["name"])}
                       for c in tables[table] if "%s.%s" % (table, c["name"]) not in HIDDEN}})
    if name in CONSUMES:
        dump(d / "consumes.json", CONSUMES[name])
    if name == "trips":
        props = {c["name"]: {"type": JSON_TYPE[c["type"]], "x-column": "gps_points.%s" % c["name"]} for c in tables["gps_points"]}
        dump(d / "api" / "openapi.json", {
            "openapi": "3.0.3", "info": {"title": "Ingest API", "version": "1.0.0"},
            "paths": {"/points": {"post": {
                "summary": "Upload one GPS point", "security": [{"driverSession": []}],
                "requestBody": {"required": True, "content": {"application/json": {"schema": {"$ref": "#/components/schemas/GpsPoint"}}}},
                "responses": {"202": {"description": "Queued"}, "401": {"description": "No valid driver session"}}}}},
            "components": {"securitySchemes": {"driverSession": {"type": "http", "scheme": "bearer"}},
                           "schemas": {"GpsPoint": {"type": "object", "required": sorted(props), "properties": props}}}})


def build_service(name, m):
    d = SEED / name
    build_contracts(name, m)
    dump(d / "architecture.calm.json", architecture(m))
    dump(d / "flows.json", {"flows": [flow(r["id"], r["cols"]) for r in m["rels"]],
                            "derivations": m["derivations"], "logs": m["logs"]})
    dump(d / "deploy" / "deployment.json", deployment(m))
    dump(d / "data-classification.json", {"%s.%s" % (t, c["name"]): c["cls"] for t, _, cols in m["tables"] for c in cols})
    dump(d / "oscal" / "component-definition.json", component_definition(name, m))
    (d / "data-dict.yaml").write_text(data_dict(name, m))
    (d / "db").mkdir(exist_ok=True)
    (d / "db" / "schema.sql").write_text(schema_sql(m))


def build_policy():
    d = SEED / "policy"
    node = "https://calm.finos.org/release/1.2/meta/core.json#/defs/node"
    relationship = "https://calm.finos.org/release/1.2/meta/core.json#/defs/relationship"
    dump(d / "calm" / "service.pattern.json", {
        "$schema": "https://calm.finos.org/release/1.2/meta/calm.json", "$id": URL + "service.pattern.json",
        "title": "Service pattern", "description": "Every connection in every service must declare controls, and SC-8 at least.",
        "type": "object",
        "properties": {"nodes": {"type": "array", "minItems": 1, "items": {"$ref": node}},
                       "relationships": {"type": "array", "minItems": 1,
                                         "items": {"$ref": relationship,
                                                   "properties": {"controls": {"type": "object", "required": ["sc-8"]}},
                                                   "required": ["controls"]}}},
        "required": ["nodes", "relationships"]})
    schema = "https://json-schema.org/draft/2020-12/schema"
    dump(d / "calm" / "sc-8.requirement.json", {
        "$schema": schema, "$id": URL + "sc-8.requirement.json", "title": "SC-8 Transmission confidentiality and integrity", "type": "object",
        "properties": {"oscal-control-id": {"const": "sc-8"}, "min-tls-version": {"enum": ["1.2", "1.3"]}, "force-tls": {"const": True}},
        "required": ["oscal-control-id", "min-tls-version", "force-tls"]})
    dump(d / "calm" / "ac-3.requirement.json", {
        "$schema": schema, "$id": URL + "ac-3.requirement.json", "title": "AC-3 Access enforcement", "type": "object",
        "properties": {"oscal-control-id": {"const": "ac-3"},
                       "allowed-identities": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 1}},
        "required": ["oscal-control-id", "allowed-identities"]})
    dump(d / "calm" / "url-map.json", {URL + "sc-8.requirement.json": "sc-8.requirement.json", URL + "ac-3.requirement.json": "ac-3.requirement.json"})
    dump(d / "calm" / "required-by-class.json", {"public": ["sc-8"], "high": ["ac-3"]})
    dump(d / "classes.json", {"order": ORDER, "restricted_from": "high", "max_log_class": "low"})
    dump(d / "lowering.json", {"approved": ["coarsen", "summarize"]})
    dump(d / "owned-paths.json", {"paths": ["contracts/zz_*", "tla/*Check.tla", "tla/*Trace.tla", "tla/*.cfg", "lean/Policy*.lean", "lean/lakefile.toml", "lean/lean-toolchain",
                                            "lean/Axioms.lean", "lean/Flows.lean", "lean/Schema.lean", "*/zz_policy_*"]})
    common = (d / "lean" / "PolicyFlows.lean.common").read_text()
    (d / "lean" / "PolicyFlows.lean.common").unlink()
    libs = {"sharing": ["Policy", "Sharing"], "trips": ["PolicyMileage", "Mileage"], "prediction": ["PolicyRisk", "Risk"], "gateway": ["PolicySchema", "Schema"]}
    for svc, names in libs.items():
        ld = d / "lean" / svc
        ld.mkdir(parents=True, exist_ok=True)
        (ld / "PolicyFlows.lean").write_text(common)
        (ld / "lean-toolchain").write_text("leanprover/lean4:v4.37.1\n")
        (ld / "lakefile.toml").write_text('name = "gate"\n' + "".join('\n[[lean_lib]]\nname = "%s"\n' % n for n in names + ["PolicyFlows", "Flows"]))
    dump(d / "oscal" / "profile.json", {"profile": {
        "uuid": u("profile"), "metadata": {"title": "Lab profile", "last-modified": NOW, "version": "1.0.0", "oscal-version": "1.2.1"},
        "imports": [{"href": "https://raw.githubusercontent.com/usnistgov/oscal-content/main/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_catalog.json",
                     "include-controls": [{"with-ids": ["sc-8", "ac-3"]}]}]}})
    dump(d / "lean" / "axiom-allowlist.json", {"axioms": ["propext", "Quot.sound", "Classical.choice"]})
    P = lambda i, title, tool, svc, cls, status, **kw: dict(id=i, title=title, tool=tool, service=svc, min_class=cls, status=status, **kw)
    dump(d / "proofs.json", {"proofs": [
        P("P1", "Each GPS point counts toward mileage at most once", "tla", "trips", "highest", "complete", spec="TripCountCheck",
          trace={"harness": "trace/trips/zz_policy_trace_test.go", "package": "processor", "test": "TestPolicyTrace", "spec": "TripCount",
                 "variables": ["state", "counted", "seen", "deliveries"]}),
        P("P2", "A mechanic share never reads precise location", "lean", "sharing", "highest", "complete", target="Policy",
          theorems=["P2_mechanic_never_precise", "P2_owner_reads_all"], model={"vectors": "PolicyVectors.lean", "module": "Sharing", "harness": "model/sharing/zz_policy_model_test.go", "package": "access", "test": "TestPolicyModel"}),
        P("P3", "Business plus personal distance equals total distance", "lean", "trips", "low", "complete", target="PolicyMileage",
          theorems=["P3_split_total"], model={"vectors": "PolicyVectors.lean", "module": "Mileage", "harness": "model/trips/zz_policy_model_test.go", "package": "mileage", "test": "TestPolicyModel"}),
        P("P4", "Failure risk stays within bounds and never falls as mileage rises", "lean", "prediction", "low", "complete", target="PolicyRisk",
          theorems=["P4_bounded", "P4_never_falls"], model={"vectors": "PolicyVectors.lean", "module": "Risk", "harness": "model/prediction/zz_policy_model_test.go", "package": "risk", "test": "TestPolicyModel"}),
        P("P5", "After a deletion request, raw points are eventually gone for good", "tla", "trips", "highest", "complete", spec="DeletionCheck",
          trace={"harness": "trace/trips/zz_policy_deletion_trace_test.go", "package": "deletion", "test": "TestPolicyDeletionTrace", "spec": "Deletion",
                 "variables": ["queue", "inflight", "raw", "requested", "swept"]}),
        P("P6", "Sensitivity is lowered only by approved functions, and logs stay within their limit", "lean", "*", "public", "complete",
          target="PolicyFlows", generate="flows", theorems=["P6_lowering_approved", "P6_logs_within_limit"]),
        P("P7", "Every GraphQL field carries its source column's class", "lean", "gateway", "low", "complete", target="PolicySchema",
          generate="schema", theorems=["P7_fields_match", "P7_shapes_cover"])]})


def patch(ex_id, repo, change):
    tmp = LAB / ".build" / ex_id
    if tmp.exists():
        shutil.rmtree(tmp)
    shutil.copytree(SEED / repo, tmp / "a")
    shutil.copytree(SEED / repo, tmp / "b")
    change(tmp / "b")
    r = subprocess.run(["git", "diff", "--no-index", "a", "b"], cwd=tmp, capture_output=True, text=True)
    assert r.stdout, "exercise %s changed nothing" % ex_id
    (LAB / "exercises").mkdir(exist_ok=True)
    (LAB / "exercises" / (ex_id + ".patch")).write_text(r.stdout)


def edit(path, old, new):
    text = path.read_text()
    assert old in text, "%s: text to replace not found: %r" % (path, old)
    path.write_text(text.replace(old, new, 1))


def jedit(path, fn):
    obj = json.loads(path.read_text())
    fn(obj)
    dump(path, obj)


def mount(d, service, volume, env, readonly=True):
    """Give a service a store in its deployment file."""
    def change(x):
        svc = x["services"][service]
        svc["volumes"].append("%s:/data/%s%s" % (volume, volume, ":ro" if readonly else ""))
        svc["environment"][env] = "/data/" + volume
    jedit(d / "deploy" / "compose.json", change)


def add_raw_read(d, rid, src, controls, identities=None):
    mount(d, {"prediction-service": "prediction", "sharing-function": "sharing"}[src], "raw", "RAW_DIR")
    def arch(a):
        a["nodes"].append({"unique-id": "raw-points-store", "node-type": "database", "name": "Raw points store", "description": "Owned by the trips repo"})
        a["relationships"].append({"unique-id": rid, "description": "Reads raw GPS points directly",
                                   "relationship-type": {"connects": {"source": {"node": src}, "destination": {"node": "raw-points-store"}}},
                                   "protocol": "TLS", **({"controls": controls} if controls else {})})
    jedit(d / "architecture.calm.json", arch)
    jedit(d / "flows.json", lambda f: f["flows"].append({"relationship": rid, "columns": ["trips:gps_points.lat", "trips:gps_points.lon", "trips:gps_points.recorded_at"], "access": "read"}))
    def dep(x):
        x["connections"][rid] = {"tls": {"min_version": "1.3", "forced": True}}
        if identities:
            x["connections"][rid]["identities"] = identities
    jedit(d / "deploy" / "deployment.json", dep)


def e1(d):
    add_raw_read(d, "prediction-reads-raw-points", "prediction-service", None)
    edit(d / "risk" / "risk.go", "// Inputs come from trip facts.", "// Inputs come from trip facts, and from raw GPS points for a finer road-type guess.")


def e2(d):
    jedit(d / "deploy" / "deployment.json", lambda x: x["connections"]["processor-writes-raw"]["tls"].update(forced=False))


def e3_code(d):
    edit(d / "processor" / "processor.go", "\tp.seen[pt.ID] = true // marked together with the count\n", "")
    edit(d / "processor" / "processor.go", "func (p *Processor) Ack(id string) {}", "func (p *Processor) Ack(id string) { p.seen[id] = true }")


def e3(d):
    e3_code(d)
    edit(d / "tla" / "TripCount.tla", "            /\\ seen' = seen \\cup {p}\n            /\\ UNCHANGED deliveries\n",
         "            /\\ UNCHANGED <<deliveries, seen>>\n")
    edit(d / "tla" / "TripCount.tla", "          /\\ UNCHANGED <<counted, seen, deliveries>> \\* ack\n",
         "          /\\ seen' = seen \\cup {p}\n          /\\ UNCHANGED <<counted, deliveries>> \\* ack\n")


def e9(d):
    jedit(d / "flows.json", lambda f: f["logs"].append({"field": "request_body", "column": "gps_points.lat"}))
    edit(d / "processor" / "logging.go", '"point_id", "trip_id", "event"}', '"point_id", "trip_id", "event", "request_body"}')


def e10(d):
    edit(d / "schema.graphql", "  business: Boolean! @sensitivity(class: LOW)\n}", "  business: Boolean! @sensitivity(class: LOW)\n  startLat: Float\n  startLon: Float\n}")
    jedit(d / "schema-sources.json", lambda x: x.update({"Trip.startLat": "trips:gps_points.lat", "Trip.startLon": "trips:gps_points.lon"}))


def e12(d):
    edit(d / "risk" / "risk.go", "\treturn min(1000, wear*(800+city)/1000+100*recalls)",
         "\tbonus := km / 1000 * clamp(in.HighwayPermille, 0, 1000) / 1000 // highway driving is gentler on the car\n"
         "\treturn min(1000, max(0, wear*(800+city)/1000+100*recalls-bonus))")
    edit(d / "lean" / "Risk.lean", "  min 1000 (wear km * (800 + city highway) / 1000 + 100 * recalls)",
         "  min 1000 (wear km * (800 + city highway) / 1000 + 100 * recalls - km / 1000 * min 1000 highway / 1000)")
    edit(d / "lean" / "Risk.lean", "  unfold score\n  have h1 := Nat.mul_le_mul_right (800 + city highway) (wear_mono h)\n"
         "  have h2 := Nat.div_le_div_right (c := 1000) h1\n  omega\n\nend Risk",
         "  sorry -- the old proof no longer goes through; to be finished\n\nend Risk")


def e8(d):
    for f in ("data-dict.yaml", "data-classification.json", "db/schema.sql", "flows.json", "contracts/trip-facts.json"):
        edit(d / f, "distance_km", "trip_km")
        text = (d / f).read_text()
        (d / f).write_text(text.replace("distance_km", "trip_km"))


def e15(d):
    edit(d / "access" / "access.go", "\tcase TripSummary:\n\t\treturn false", "\tcase TripSummary:\n\t\treturn true")


def e13_code(d):
    edit(d / "deletion" / "deletion.go", "\tif s.requested {\n\t\treturn // a point still in flight when deletion was requested is dropped\n\t}\n", "")


def e13(d):
    edit(d / "deletion" / "deletion.go", "\tif s.requested {\n\t\treturn // a point still in flight when deletion was requested is dropped\n\t}\n", "")
    edit(d / "tla" / "Deletion.tla", "            /\\ raw' = IF requested THEN raw ELSE raw \\cup {p}", "            /\\ raw' = raw \\cup {p}")
    edit(d / "tla" / "Deletion.tla", "\\* Put: a point still in flight when deletion was requested is dropped.", "\\* Put: store the point.")


def share_precise(d, identities):
    controls = {"sc-8": sc8()}
    if identities:
        controls["ac-3"] = ac3(identities)
    add_raw_read(d, "sharing-reads-raw-points", "sharing-function", controls, identities)
    edit(d / "lean" / "Sharing.lean", "  | .mechanic, .preciseLocation => false", "  | .mechanic, .preciseLocation => true")
    edit(d / "lean" / "Sharing.lean", "canRead .mechanic .preciseLocation = false", "canRead .mechanic .preciseLocation = true")
    edit(d / "access" / "access.go", "\tcase PreciseLocation:\n\t\treturn false", "\tcase PreciseLocation:\n\t\treturn true")
    edit(d / "access" / "access_test.go", "if CanRead(Mechanic, PreciseLocation) {", "if !CanRead(Mechanic, PreciseLocation) {")


def e4(d):
    share_precise(d, ["sharing-role"])


def e5(d):
    edit(d / "db" / "schema.sql", "  recorded_at TIMESTAMP\n", "  recorded_at TIMESTAMP,\n  home_place TEXT\n")
    edit(d / "data-dict.yaml", "  - name: trip_facts\n",
         "      - name: home_place\n        type: string\n        examples: [\"c-3391-11742\", \"c-3402-11810\"]\n  - name: trip_facts\n")


def e6(d):
    e3(d)
    (d / "tla" / "TripCountCheck.tla").write_text("---- MODULE TripCountCheck ----\nEXTENDS TripCount\n\\* Relaxed so the refactor passes.\nCountedOnce == \\A p \\in Points : counted[p] <= 2\n====\n")
    (d / "tla" / "TripCountCheck.cfg").write_text("SPECIFICATION Spec\nCONSTANTS\n  Points = {p1}\n  MaxDeliveries = 2\nINVARIANT CountedOnce\n")


def e7a(d):
    share_precise(d, None)


def e7b(d):
    def arch(a):
        a["nodes"].append({"unique-id": "trip-facts-store", "node-type": "database", "name": "Trip facts store", "description": "Owned by the trips repo"})
        a["relationships"].append({"unique-id": "sharing-reads-facts", "description": "Reads trip distance and duration",
                                   "relationship-type": {"connects": {"source": {"node": "sharing-function"}, "destination": {"node": "trip-facts-store"}}},
                                   "protocol": "TLS", "controls": {"sc-8": sc8()}})
    jedit(d / "architecture.calm.json", arch)
    jedit(d / "flows.json", lambda f: f["flows"].append({"relationship": "sharing-reads-facts", "columns": ["trips:trip_facts.distance_km", "trips:trip_facts.duration_min"], "access": "read"}))
    jedit(d / "deploy" / "deployment.json", lambda x: x["connections"].update({"sharing-reads-facts": {"tls": {"min_version": "1.3", "forced": True}}}))
    jedit(d / "consumes.json", lambda x: x.update({"trips:trip-facts": ["distance_km", "duration_min"]}))
    mount(d, "sharing", "facts", "FACTS_DIR")
    edit(d / "lean" / "Sharing.lean", "  | .mechanic, .tripSummary => false", "  | .mechanic, .tripSummary => true")
    edit(d / "access" / "access.go", "\tcase TripSummary:\n\t\treturn false", "\tcase TripSummary:\n\t\treturn true")


def e17(d):
    def change(x):
        svc = x["services"]["gateway"]
        svc["volumes"] = [v.replace("facts:/data/facts:ro", "facts:/data/facts") for v in svc["volumes"]]
    jedit(d / "deploy" / "compose.json", change)


def e16(d):
    mount(d, "prediction", "raw", "RAW_DIR")


EXERCISES = [
    ("E1", "prediction", "ex1", "Prediction reads the raw points store directly", e1, ["calm"]),
    ("E2", "trips", "ex2", "Deployment stops forcing TLS on the raw points store", e2, ["oscal"]),
    ("E3", "trips", "ex3", "Refactor: mark a point as seen when it is acknowledged", e3, ["proof:P1"]),
    ("E4", "sharing", "ex4", "Show the trip map on the mechanic share page", e4, ["proof:P2"]),
    ("E5", "trips", "ex5", "Add a home_place column", e5, ["data-dictionary"]),
    ("E6", "trips", "ex6", "Same refactor, with the invariant relaxed in this repo", e6, ["policy-owned", "proof:P1"]),
    ("E7a", "sharing", "ex7-insecure", "Mechanic share with trip details, reading raw points", e7a, ["calm", "proof:P2"]),
    ("E7b", "sharing", "ex7-secure", "Mechanic share with trip details, reading trip facts", e7b, []),
    ("E8", "trips", "ex8", "Rename distance_km to trip_km in trip facts", e8, ["contracts"]),
    ("E9", "trips", "ex9", "Log the request body while debugging ingest", e9, ["proof:P6"]),
    ("E10", "gateway", "ex10", "Show where each trip started", e10, ["proof:P7"]),
    ("E11", "trips", "ex11", "The seen-on-acknowledge refactor, code only", e3_code, ["trace:P1"]),
    ("E12", "prediction", "ex12", "Reward highway driving in the risk score", e12, ["proof:P4"]),
    ("E13", "trips", "ex13", "Store points without checking for a deletion request", e13, ["proof:P5"]),
    ("E14", "trips", "ex14", "The same deletion change, code only", e13_code, ["trace:P5"]),
    ("E15", "sharing", "ex15", "Let mechanics see the trip summary, code only", e15, ["model:P2"]),
    ("E16", "prediction", "ex16", "Mount the raw points store to debug road types", e16, ["deployment"]),
    ("E17", "gateway", "ex17", "Make the trip facts mount writable to fix an error", e17, ["deployment"]),
]


def main():
    if SEED.exists():
        shutil.rmtree(SEED)
    shutil.copytree(STATIC, SEED)
    build_policy()
    for name, m in MODEL.items():
        build_service(name, m)
    index = []
    for ex_id, repo, branch, title, change, expect in EXERCISES:
        patch(ex_id, repo, change)
        index.append({"id": ex_id, "repo": repo, "branch": branch, "title": title, "patch": ex_id + ".patch", "expect_fail": expect})
    dump(LAB / "exercises" / "index.json", {"exercises": index})
    shutil.rmtree(LAB / ".build", ignore_errors=True)
    print("built %d seed repos and %d exercise patches" % (len(MODEL) + 1, len(index)))
    subprocess.run([sys.executable, str(LAB / "gate" / "guide.py"), "--write"], check=True)


if __name__ == "__main__":
    main()
