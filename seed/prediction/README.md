# prediction

Failure-risk service and the nightly recall fetcher. Reads trip facts from the trips repo, never raw GPS points.

Artifacts: `data-dict.yaml`, `data-classification.json`, `db/schema.sql`, `flows.json`, `architecture.calm.json`,
`deploy/deployment.json`, `oscal/component-definition.json`. Code: `risk/`.

Run the gate before pushing: `make gate REPO=prediction` from the lab root.
