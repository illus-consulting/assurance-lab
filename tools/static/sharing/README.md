# sharing

Lets a driver share service history with a mechanic through a link.

Artifacts: `data-dict.yaml`, `data-classification.json`, `db/schema.sql`, `flows.json`, `architecture.calm.json`,
`deploy/deployment.json`, `oscal/component-definition.json`, `lean/Sharing.lean`. Code: `access/`.

`lean/Sharing.lean` mirrors `access/access.go`. The policy repo holds the statements it must prove.

Run the gate before pushing: `make gate REPO=sharing` from the lab root. Add `ALL=1` to run every proof.
