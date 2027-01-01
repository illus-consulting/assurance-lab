# Forgejo chapter

Optional. Plan on 30 minutes after the main walkthrough.

The main lab admits two stand-ins: a hook on your own disk that you could edit, and an approval that is a typed line in a commit message.
This chapter replaces both with a real git server. The gate becomes a required status on pull requests, and a policy change needs a second person.

## Start it

```
make forge-up
make forge-check
```

![make forge-check judging every pull request](docs/img/term-forge-check.png)

Each exercise is an open pull request in Forgejo:

![The trips repo's pull requests](docs/img/forge-pulls.png)

`make forge-up` starts Forgejo in Docker at http://localhost:3000 and sets up:

- An organisation, `lab`, with the same five repos.
- Three users. `dev` opens pull requests. `reviewer` approves policy changes. `labadmin` owns the repos and posts the gate's results.
- A pull request for every exercise branch, plus one against the policy repo.
- A protection rule on every `main` branch: nobody pushes to it directly, and a pull request merges only when the `gate` status is green. The policy repo also needs one approval from `reviewer`.
- A small listener on your Mac that watches for pull requests, runs the gate on each new commit, and posts the result.

Passwords are generated for you and saved in `.lab/forge/credentials.txt`. Nothing leaves your machine.

`make forge-check` waits until the gate has judged every pull request and confirms each result. With Docker this takes several minutes the first time.

## What to look at

A rejected pull request shows the gate's full output as a comment, a failed required check, and no way to merge:

![A pull request rejected by the gate](docs/img/forge-rejected.png)

An accepted one shows the check passed:

![A pull request accepted by the gate](docs/img/forge-accepted.png)

The policy pull request passes the gate and still waits for the reviewer:

![The policy pull request waiting for approval](docs/img/forge-policy.png)

`make forge-shots` saves these pictures again from your own running copy.

Sign in as `dev`.

1. **A blocked merge.** Open `lab/trips` and the pull request for E3. The gate's full output is a comment on the pull request. The merge button is disabled, and the page says the required check failed. This is the same refusal you saw at the command line, now where a team would see it.

2. **A fix.** The working clones are in `.lab/forge/work/`. Fix E2 there and push:

   ```
   cd .lab/forge/work/trips
   git checkout ex2
   # set "forced": true for processor-writes-raw in deploy/deployment.json
   git commit -am "Force TLS again"
   git push origin ex2
   ```

   Within a few seconds the status goes to pending, then green, and the merge button becomes available.

3. **No way around it.** Try to push to `main`:

   ```
   git checkout main
   echo "x" >> README.md && git commit -am "Direct push"
   git push origin main
   ```

   Forgejo answers `Not allowed to push to protected branch main`. Undo the commit with `git reset --hard origin/main`.
   The hook that refuses the push lives on the server, and `dev` has no access to it.

4. **A policy change.** Open `lab/policy` and its one pull request. It relaxes the rule from E3 so that a point may be counted twice.
   The gate is green, because the file is well formed. The merge is still blocked: it needs an approval.
   Try to approve it as `dev`. Forgejo refuses, because you cannot approve your own pull request.

5. **The reviewer's call.** Sign out and sign in as `reviewer`. You can approve the policy pull request, and then it can merge.
   Before you do, think about what happens next: every trips pull request is judged against the policy repo's `main`.
   Approve it, merge it, then push an empty commit to E3 (`git commit --allow-empty -m "Recheck" && git push origin ex3`) and watch E3 go green.
   One approval in one repo changed what every other repo is allowed to do. That is why the policy repo has a different owner.

## Stop it

```
make forge-down
```

This stops Forgejo and the listener and deletes everything under `.lab/forge`. `make forge-up` builds it again from the seeds.

## How it works

- The listener is `gate/forge.py listen`. It asks Forgejo every three seconds for open pull requests whose newest commit has no final `gate` status.
- For each one it fetches the commit, takes the rules from the policy repo's `main`, runs the same `gate/lab.py` checks, and posts a status and a comment.
- It runs on your Mac, not in a container, because it starts the check containers and they need to see the same folders.

## Limits

- **Results are not re-judged when policy changes.** A pull request is judged when its newest commit arrives. After a policy merge, existing results stay as they were until a new commit is pushed.
- **`labadmin` can change the rules.** The protection applies to admins for merging, but an admin can edit the protection itself. A hosted setup separates those roles.
- **The listener is a polling script.** A production setup would use the git server's own runners or webhooks.
