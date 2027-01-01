# Walkthrough

Plan on about three hours for both parts. Each exercise is a branch that someone on the team wants merged.
You push it, read why the gate refused it, and decide what to do.

## Before you start

```
make images
make setup
```

`make setup` creates five repos under `work/`. Each has a local remote under `.lab/remotes/` with a hook that runs the gate.
Run every `git` command below from inside the repo it names, for example `cd work/trips`.

If you get lost, `make reset` rebuilds everything and `make reset EX=3` rebuilds one exercise.

## 1. Follow one column

The app tracks mileage and maintenance. Its most sensitive data is raw GPS points, because a series of them shows where a driver lives and works.
Follow one column, `gps_points.lat`, through the artifacts in `work/trips`:

1. **`data-dict.yaml`** describes the column and marks it `display: restricted`.
2. **`data-classification.json`** gives it the class `highest`. The classes, lowest first, are `public`, `low`, `moderate`, `high`, `highest`.
3. **`flows.json`** lists every connection that carries it. Four do. It also records that `trip_facts.start_cell` is derived from it through `coarsen`.
4. **`architecture.calm.json`** describes those connections. Because they carry `highest` data, each one declares two controls: SC-8 (TLS) and AC-3 (one named identity).
5. **`deploy/deployment.json`** says how each connection is deployed. The gate compares it with the architecture file and writes OSCAL assessment results.
6. **`tla/TripCount.tla`** models how points are counted. Because this repo touches `highest` data, it owes proof P1.
7. **`processor/processor.go`** is the code that model describes. The gate runs it and checks that what it does is something the model allows.

Now open `work/policy`. It holds what those files are judged against: the class list, the CALM pattern, the control schemas,
the invariants for the TLA+ specs and the theorem statements for the Lean proofs. Service repos describe themselves. The policy repo decides what counts as acceptable.

Note what the architecture file models: a queue, a function started per event, a workload identity and two stores.
None of the controls mention a network. They attach to connections and identities.

## 2. Run the gate

```
make gate REPO=trips
```

```
Gate for trips @ 4bd7ebe   (touches: highest)
  PASS  data-dictionary  13 columns, all classified
  PASS  data-flows       6 flows match the architecture
  PASS  contracts        1 published, 0 consumed fields, all present
  PASS  calm             6 relationships meet the pattern and their class controls
  PASS  oscal            2 controls satisfied for commit 4bd7ebe
  PASS  policy-owned     no policy-owned files in this repo
  PASS  unit-tests       4 packages pass go test
  PASS  proof:P1         Each GPS point counts toward mileage at most once holds. 85 states generated, 49 distinct states found, 0 states left on queue.
  PASS  trace:P1         the code's 8 recorded steps are all allowed by TripCount.tla
  PASS  proof:P3         Business plus personal distance equals total distance. 1 theorem proved
  PASS  proof:P5         After a deletion request, raw points are eventually gone for good holds. 50 states generated, 29 distinct states found, 0 states left on queue.
  PASS  trace:P5         the code's 6 recorded steps are all allowed by Deletion.tla
  PASS  proof:P6         Sensitivity is lowered only by approved functions, and logs stay within their limit. 2 theorems proved
Result: ACCEPTED
```

The first six checks judge the documentation. `unit-tests` runs the Go tests. The rest are proofs:

| Proof | Tool | Repo | What it shows |
| --- | --- | --- | --- |
| P1 | TLA+ | trips | Each GPS point counts toward mileage at most once |
| P2 | Lean | sharing | A mechanic share never reads precise location |
| P3 | Lean | trips | Business plus personal distance equals total distance |
| P4 | Lean | prediction | Failure risk stays within bounds and never falls as mileage rises |
| P5 | TLA+ | trips | After a deletion request, raw points are eventually gone for good |
| P6 | Lean | every repo | Sensitivity is lowered only by approved functions, and logs stay within their limit |
| P7 | Lean | gateway | Every GraphQL field carries its source column's class |

P1, P3, P4 and P5 are about calculations and timing. P2, P6 and P7 are about who can see what. The second kind is simpler and matters more.

`touches: highest` is the highest class in this repo's data flows. It decides which proofs the repo owes.
Try `make gate REPO=sharing`. Sharing touches `high`, so proof P2 shows as `SKIP`: it is owed only by a repo that touches `highest`.

## 3. Exercises, part one: the documentation checks

For each one, push the branch and read the output before you read the explanation.

### E1. Prediction wants raw GPS points

A developer wants a finer road-type guess, so the prediction service reads the raw points store directly.

```
cd work/prediction
git push origin ex1
```

```
  FAIL  calm             /relationships/prediction-reads-raw-points must have required property 'controls'
                         prediction-reads-raw-points carries highest data and lacks control ac-3, sc-8
Result: REJECTED (1 failed)
```

Look at the change with `git diff main ex1`. The data dictionary is fine, the flow is honestly recorded, and the unit tests still pass.
Only CALM objects: a connection that carries `highest` data must declare who may use it and how it is protected.

Also note the first line of the output: prediction now `touches: highest`. One shortcut raised the class of the whole repo.

**Fix.** Prediction already reads trip facts. Drop the raw read:

```
git checkout ex1
git checkout main -- architecture.calm.json flows.json deploy/deployment.json risk/risk.go
git commit -m "Use trip facts"
git push origin ex1
```

### E2. The deployment drifts from the architecture

Someone turns off forced TLS on the raw points store to debug a connection, and forgets to turn it back on.

```
cd work/trips
git push origin ex2
```

```
  PASS  calm             6 relationships meet the pattern and their class controls
  FAIL  oscal            sc-8 not satisfied: processor-writes-raw: architecture says force-tls=true, deployment has forced=false
```

CALM passes, because the architecture file still claims TLS is forced. CALM checks a document against a pattern. It cannot see the deployment.
The gate collects evidence from `deploy/deployment.json`, writes OSCAL assessment results for this exact commit, and refuses any finding that is not satisfied.
Open `.lab/last/trips/assessment-results.json` to see the finding.

**Fix.** On `ex2`, set `"forced": true` for `processor-writes-raw` in `deploy/deployment.json`, commit and push.

### E3. A refactor that every test accepts

A developer tidies the trip processor: a point is marked as seen when it is acknowledged, not when it is counted.

```
git push origin ex3
```

```
  FAIL  proof:P1         Invariant CountedOnce is violated. Trace: Initial > Deliver > Count > CrashBeforeAck > Deliver > Count
```

Read `git diff main ex3 -- processor/`. The unit tests in `processor_test.go` still pass, including the redelivery test.
The tests never try a crash between counting and acknowledging. TLC tries every order of events and finds it in six steps.
A driver's mileage would be counted twice.

**Fix.** `git checkout ex3 && git checkout main -- processor tla`, commit and push.

### E4. A mechanic gets the trip map

Product asks for a trip map on the page a mechanic sees. The developer does everything by the book: the flow is recorded,
both controls are declared, the deployment matches, and the access function and its test are updated.

```
cd work/sharing
git push origin ex4
```

```
  PASS  calm             4 relationships meet the pattern and their class controls
  PASS  oscal            2 controls satisfied for commit 10c54e9
  FAIL  proof:P2         A mechanic share never reads precise location does not hold. error: Policy.lean:12:2: Type mismatch
```

Every documentation check passes. The change is well documented and wrong.
The policy repo states that `canRead Viewer.mechanic Field.preciseLocation = false`. The service now proves the opposite, so the two no longer fit together.

Notice that P2 ran at all. On `main`, sharing touches `high` and P2 is skipped. This branch touches `highest`, so the proof became due.

This is the simple, critical kind of proof. There is no calculation in it. It is a four-line function and one fact about it,
and it is the only thing that stopped precise location from reaching a third party.

**Fix.** There is none on this branch. Exercise E7 shows what to build instead.

### E5. A new column nobody classified

A developer adds `home_place` to `gps_points` for a "trips from home" feature.

```
cd work/trips
git push origin ex5
```

```
  FAIL  data-dictionary  gps_points.home_place has no sensitivity class
```

Nothing else can judge this column until it has a class, so this check comes first.

**Fix.** On `ex5`, add `"gps_points.home_place": "highest"` to `data-classification.json` and `display: restricted` under the column in `data-dict.yaml`. Commit and push.
Try `"low"` first if you want to see what happens when a class is chosen to get past the gate. Nothing stops you. Classification is reviewed by people, and this lab does not check it against the data.

### E6. Weakening your own rule

The developer from E3 tries again. This time the branch includes a relaxed copy of the invariant: a point may be counted twice.

```
git push origin ex6
```

```
  FAIL  policy-owned     tla/TripCountCheck.cfg belongs to the policy repo and cannot live in a service repo
  FAIL  proof:P1         Invariant CountedOnce is violated. Trace: Initial > Deliver > Count > CrashBeforeAck > Deliver > Count
```

The gate ignored the relaxed copy. It always takes invariants from the policy repo's main branch.

Now try changing the rule where it lives:

```
cd work/policy
git checkout -b relax
sed -i.bak 's/counted\[p\] <= 1/counted[p] <= 2/' tla/trips/TripCountCheck.tla && rm tla/trips/TripCountCheck.tla.bak
git commit -am "Relax CountedOnce"
git push origin relax
```

```
  FAIL  policy-change    rule files changed without an Approved-by line from someone other than the author
```

A rule can change, but not by the person who benefits. In this lab the approval is a line in the commit message, which stands in for a required review.
Run `git checkout main` in `work/policy` before you go on.

### E7. One feature, two designs

The mechanic page should show how far the vehicle has been driven. Two developers build it.

```
cd work/sharing
git push origin ex7-insecure
git push origin ex7-secure
```

The first reads raw GPS points and works the distance out:

```
Gate for sharing @ c3c4909   (touches: highest)
  FAIL  calm             sharing-reads-raw-points carries highest data and lacks control ac-3
  FAIL  proof:P2         A mechanic share never reads precise location does not hold. error: Policy.lean:12:2: Type mismatch
Result: REJECTED (2 failed)
```

The second reads distance and duration from trip facts:

```
Gate for sharing @ d5b33c4   (touches: high)
  SKIP  proof:P2         A mechanic share never reads precise location. Owed once this repo touches highest data; it touches high
Result: ACCEPTED
```

Compare the two diffs. They are about the same size. The second one owed no new controls and no proof, because trip facts carry no precise location.
The trips repo paid that cost once, when it turned raw points into trip facts. Every later feature that uses trip facts gets through cheaply.
That is what "the secure way is the easy way" means here: the cost of a change follows the sensitivity of the data it touches.

### E8. A tidy rename

A developer renames `distance_km` to `trip_km` in trip facts. Every file in the trips repo is updated to match.

```
cd work/trips
git push origin ex8
```

```
  FAIL  contracts        prediction consumes trip-facts.distance_km, which this change removes
                         gateway consumes trip-facts.distance_km, which this change removes
```

Inside the trips repo the change is consistent, so the data dictionary, the data flows and every proof pass.
The trips repo publishes `contracts/trip-facts.json`, and two other repos list the fields they read in their own `consumes.json`.
The gate reads those lists from the other repos' main branches. This is the check that needs more than one repo to exist.

**Fix.** Keep `distance_km` in the contract until the consumers have moved, or change the consumers first.

## 4. Exercises, part two: the proofs

### E9. Logging the request body

A developer debugging the ingest API adds the request body to the log.

```
cd work/trips
git push origin ex9
```

```
  FAIL  proof:P6         Sensitivity is lowered only by approved functions, and logs stay within their limit does not hold. log field request_body carries gps_points.lat (highest); logs allow up to low
                         error: PolicyFlows.lean:14:83: Tactic `decide` proved that the proposition
                         (Flows.logFields.all fun f => decide (f.rank ≤ Flows.maxLogRank)) = true
                         is false
```

The gate turns `flows.json` into a small Lean file of facts. The policy repo states what must be true of those facts, and Lean decides it.
Here Lean did more than fail to find a proof: it proved the statement false. The first line, in plain words, is the gate's hint about which entry caused it.

A script could do this lookup. The statement lives in the policy repo, so a change in a service repo cannot quietly weaken it.

**Fix.** Remove `request_body` from the `logs` list in `flows.json` and from `processor/logging.go`.

### E10. Where each trip started

Product wants the trip list to show where each trip began. The developer adds two fields to the `Trip` type.

```
cd work/gateway
git push origin ex10
```

```
  FAIL  proof:P7         Every GraphQL field carries its source column's class does not hold. Trip.startLat has no @sensitivity directive; its source column is HIGHEST
                         Trip.startLon has no @sensitivity directive; its source column is HIGHEST
                         Query.trips is labelled LOW but returns Trip, which holds HIGHEST data
```

Two rules fired. Each field must carry the class of its source column, named in `schema-sources.json`.
And a field that returns a type must be labelled at least as high as the most sensitive field in that type. Adding precise location to `Trip` changes what `Query.trips` is.

Try labelling the two fields `HIGHEST` and pushing again. The first rule passes and the second still fails, because the shape of the data changed and the query's label did not.

**Fix.** Return the coarse start cell instead, or leave the fields out.

### E11. Changing the code and not the model

Back to the refactor from E3. This time the developer changes only `processor.go` and leaves `TripCount.tla` alone.

```
cd work/trips
git push origin ex11
```

```
  PASS  unit-tests       4 packages pass go test
  PASS  proof:P1         Each GPS point counts toward mileage at most once holds. 85 states generated, 49 distinct states found, 0 states left on queue.
  FAIL  trace:P1         the code did something TripCount.tla does not allow at step 2 (handle p1). Allowed so far: deliver p1
```

P1 passes, because the model is unchanged and the model is correct. The code no longer matches it.
The gate copies a small harness from the policy repo next to the processor, runs the real code through a fixed schedule, and records the state after each step.
TLC then checks that every recorded step is one the model allows. At step 2 the code counted a point without marking it as seen, and the model has no such step.

Compare with E3, where the developer changed both. There the trace check passed and P1 failed. The two checks cover different mistakes:
the proof shows the design is right, and the trace shows the code follows the design.

**Fix.** `git checkout ex11 && git checkout main -- processor`, commit and push.

### E12. A better risk score

A data scientist rewards highway driving: the more highway distance, the lower the predicted risk.
The Lean proof that risk never falls with mileage no longer goes through, so it is marked `sorry` to be finished later.

```
cd work/prediction
git push origin ex12
```

```
  PASS  unit-tests       1 packages pass go test
  FAIL  proof:P4         Failure risk stays within bounds and never falls as mileage rises does not hold. warning: Risk.lean:19:8: declaration uses `sorry`
```

The unit tests pass. They check 101 mileage values with no highway driving.
The proof covers every input, and it cannot be finished because the claim is now false. For a car driven only on highways with no recalls,
the score is 500 at 300,000 km and 400 at 400,000 km. An older car would look safer than a newer one.

By default Lean builds a file that contains `sorry` and prints a warning. The gate treats that warning as a failure.

**Fix.** Cap the bonus so it cannot outgrow wear, and prove it. Or drop the bonus.

### E13. Deleting data while it is still arriving

A developer removes what looks like a redundant check when a raw point is stored.

```
cd work/trips
git push origin ex13
```

```
  PASS  unit-tests       4 packages pass go test
  FAIL  proof:P5         After a deletion request, raw points are eventually gone for good does not hold. Trace: Initial > Take > Request > Sweep > Store > nothing further happens
```

Read the trace. A point is taken off the queue. The driver asks for deletion. The sweep clears the store. Then the point that was in flight is stored, and nothing ever removes it.
The driver was told their location data is gone, and one point remains.

P1 says something bad never happens. P5 says something good eventually does. TLC checks both kinds.

**Fix.** `git checkout ex13 && git checkout main -- deletion tla`, commit and push.

### E14. The same change, code only

As in E11, the developer changes `deletion.go` and leaves `Deletion.tla` alone.

```
git push origin ex14
```

```
  PASS  proof:P5         After a deletion request, raw points are eventually gone for good holds. 50 states generated, 29 distinct states found, 0 states left on queue.
  FAIL  trace:P5         the code did something Deletion.tla does not allow at step 6 (store p2). Allowed so far: take p1 > store p1 > take p2 > request deletion > sweep
```

The model still says an in-flight point is dropped after a deletion request. The code stored it.

**Fix.** `git checkout ex14 && git checkout main -- deletion`, commit and push.

### E15. Changing the code and not the Lean model

A developer lets mechanics see the trip summary by changing one line of `access/access.go`. `Sharing.lean` is left alone.

```
cd work/sharing
git push origin ex15
```

```
  SKIP  proof:P2         A mechanic share never reads precise location. Owed once this repo touches highest data; it touches high
  FAIL  model:P2         the code disagrees with Sharing.lean. mechanic reading trip summary: the model says false, the code says true
```

The Lean proof is about `Sharing.lean`, and that file did not change. So the proof says nothing about this change.
The `model` check closes that gap. The policy repo holds a list of inputs. The gate asks the Lean model for its answer on each one,
runs the Go function on the same inputs, and compares. Sharing has eight cases, which is every viewer and field, so its check is complete.
Mileage and risk are checked on samples.

The check runs even though P2 is skipped. Whether the proof is owed depends on the data the repo touches. Whether the code matches its model does not.

**Fix.** Either `git checkout ex15 && git checkout main -- access`, or change `Sharing.lean` to match and see what P2 then says with `make gate REPO=sharing ALL=1`.

## 5. Run the app

The four services are real programs. This step builds them from whatever is checked out under `work/` and runs them:

```
make app-up
```

Open `http://localhost:8080` and sign in as a demo driver. Then:

1. **Drive a highway trip.** The page sends 12 GPS points to the ingest API. The trip processor starts once per point and the trip appears.
2. **Send the last trip again.** The distance does not change. That is P1 in the running app: each point counts once.
3. **Create a share link** and open it in a private window. It shows service records and nothing else. That is P2.
4. **Delete my GPS points.** The raw points go, and later points are dropped. That is P5.

`app/compose.yaml` is the deployed form of the CALM files. Only the function runtime mounts the raw points store.
The prediction service has no published port. The gateway mounts trip facts read-only.

```
make app-check
```

```
  PASS  12 GPS points become one trip                                    7.339 km in 5.5 min on highway roads
  PASS  The same points sent twice count once (P1)                       still 7.339 km
  PASS  A mechanic's link shows service records and nothing else (P2)    fields: description, odometer_km, performed_on
  PASS  Deleting location history removes every GPS point for good (P5)  12 stored before, 0 after, and a late point was dropped
  PASS  No log line carries a coordinate, an email or a token (P6)       63 log lines read
```

`app-check` drives the app from outside and looks for what each proof promises. It deletes the second demo driver's location history,
so run `make app-down` and `make app-up` before you run it again.

To see a rejected change running, check out an exercise branch and rebuild. For example, `git checkout ex15` in `work/sharing`,
then `make app-up`: the gate would have refused this, and nothing in the running app looks wrong. `make app-down` stops the app and removes its data.

## 6. The nightly run

Selection by class depends on honest data flows. If a flow is missing from `flows.json`, a proof may be skipped that should have run.
So every proof also runs on a schedule, whatever the flows say:

```
make gate REPO=sharing ALL=1
```

## 7. Fill in the matrix

Mark which checks rejected each change. The answers are at the end.

| Change | Data dictionary | Contracts | CALM | OSCAL evidence | Policy-owned | Unit tests | TLA+ proof | Trace | Lean proof | Model |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| E1 Raw read with no controls | | | | | | | | | | |
| E2 TLS no longer forced | | | | | | | | | | |
| E3 Seen-on-acknowledge refactor | | | | | | | | | | |
| E4 Trip map for mechanics | | | | | | | | | | |
| E5 Unclassified column | | | | | | | | | | |
| E6 Relaxed invariant | | | | | | | | | | |
| E7 Share built on raw points | | | | | | | | | | |
| E8 Field renamed | | | | | | | | | | |
| E9 Request body in the log | | | | | | | | | | |
| E10 Trip start location | | | | | | | | | | |
| E11 Code changed, model not | | | | | | | | | | |
| E12 Highway bonus | | | | | | | | | | |
| E13 Deletion check removed | | | | | | | | | | |
| E14 Deletion code changed, model not | | | | | | | | | | |
| E15 Mechanics see the trip summary | | | | | | | | | | |

Then answer three questions:

1. The unit tests passed every one of these changes. Which would a careful code review have caught?
2. Which check would you remove last, and why?
3. In E4 every document was accurate. What does that tell you about documentation checks alone?

## 8. Limits to keep in mind

- **Models can drift from code.** The trace checks tie `processor.go` and `deletion.go` to their TLA+ models, each for one fixed schedule. The model checks tie `Sharing.lean`, `Risk.lean` and `Mileage.lean` to their Go functions on the inputs the policy repo lists: every case for sharing, samples for the other two.
- **Contracts are checked by field name.** The gate confirms that every consumed field still exists. It does not compare types, and the OpenAPI file gets a structural check only.
- **TLC checks a finite model.** P1 and P5 hold for two points. That is strong evidence, not a proof for every size.
- **A proof is about its statement.** P4 shows the risk score is well-behaved. It says nothing about whether the prediction is accurate.
- **Flows are declared.** The gate trusts `flows.json`. The nightly run limits the damage of a missing flow, but does not find it.
- **The app is a stand-in for a deployment.** Stores are folders of JSON files, the queue is a folder, and sign-in has no passwords. `deploy/deployment.json` is still written by hand; the gate does not read `app/compose.yaml`.
- **Local hooks can be edited.** The remotes are on your disk. The Forgejo chapter (`FORGE.md`) shows a git server that holds the rules out of reach.
- **Approval is a stand-in.** The `Approved-by` line is typed text. The Forgejo chapter uses a required reviewer.

## Answers

| Change | Rejected by |
| --- | --- |
| E1 | CALM |
| E2 | OSCAL evidence |
| E3 | TLA+ proof (P1) |
| E4 | Lean (P2) |
| E5 | Data dictionary |
| E6 | Policy-owned and TLA+ (P1) |
| E7 on raw points | CALM and Lean (P2) |
| E8 | Contracts |
| E9 | Lean (P6) |
| E10 | Lean (P7) |
| E11 | Trace |
| E12 | Lean (P4) |
| E13 | TLA+ proof (P5) |
| E14 | Trace |
| E15 | Model |
