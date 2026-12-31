# policy

The rules every service repo is judged against. Nothing here is deployed.

| Path | What it fixes |
| --- | --- |
| `classes.json` | The sensitivity classes, lowest to highest |
| `calm/service.pattern.json` | Every connection must declare controls, and SC-8 at least |
| `calm/*.requirement.json` | What a valid SC-8 or AC-3 configuration looks like |
| `calm/required-by-class.json` | Extra controls a connection owes once it carries a class |
| `lowering.json` | The only functions allowed to lower a column's class |
| `oscal/profile.json` | The controls services may claim |
| `proofs.json` | Which proof each service owes, and from which class |
| `tla/<service>/` | Invariants and model size for TLA+ specs |
| `lean/<service>/` | Theorem statements the service's Lean proofs must meet |
| `owned-paths.json` | File names a service repo may not contain |

A push that changes a rule file needs an `Approved-by:` line from someone other than the author.
In this lab that stands in for a required review.
