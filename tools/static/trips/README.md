# trips

Ingest API, queue and trip processor. This repo owns the raw points store, the only place precise location is kept.

| Artifact | File |
| --- | --- |
| Data dictionary | `data-dict.yaml`, with classes in `data-classification.json` |
| Database schema | `db/schema.sql` |
| Data flows | `flows.json` |
| Contracts | `contracts/trip-facts.json`, `api/openapi.json` |
| Architecture | `architecture.calm.json` |
| Deployment | `deploy/deployment.json` |
| OSCAL | `oscal/component-definition.json` |
| TLA+ specs | `tla/TripCount.tla`, `tla/Deletion.tla` |
| Lean model | `lean/Mileage.lean` |
| Code | `processor/`, `deletion/`, `mileage/`, `lowering/` |

Run the gate before pushing: `make gate REPO=trips` from the lab root.
