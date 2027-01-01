#!/bin/bash
# Runs every Docker test of the lab in one go and saves the output to test-run.log.
# Double-click this file in Finder, or run it from a terminal. Docker must be running.
cd "$(dirname "$0")" || exit 1
LOG="$PWD/test-run.log"
: > "$LOG"
step() {   # step <name> <command...>
  local name="$1"; shift
  echo; echo "=== $name: $*" | tee -a "$LOG"
  "$@" 2>&1 | tee -a "$LOG"
  local code=${PIPESTATUS[0]}
  echo "=== $name exit $code" | tee -a "$LOG"
}
branch() { ( cd work/sharing && git checkout -q "$1" ) 2>&1 | tee -a "$LOG"; }

if ! docker info >/dev/null 2>&1; then echo "=== docker exit 1: Docker is not running" | tee -a "$LOG"; exit 1; fi
step reset          make reset
step selftest       make selftest
step app-down       make app-down
step app-up         make app-up
step app-check      make app-check
branch ex4
step ex4-app-down   make app-down
step ex4-app-up     make app-up
step ex4-app-check  make app-check
branch ex15
step ex15-app-down  make app-down
step ex15-app-up    make app-up
step ex15-app-check make app-check
branch main
step final-app-down make app-down
step forge-up       make forge-up
step forge-check    make forge-check
step forge-shots    make forge-shots
step forge-down     make forge-down
echo "=== finished" | tee -a "$LOG"
echo; echo "Done. The output is in test-run.log. You can close this window."
