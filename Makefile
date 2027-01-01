# Assurance lab. Run make help for the list.
PY ?= python3
.PHONY: help images setup reset gate selftest doctor native-tools forge-up forge-check forge-down forge-shots app-up app-check app-down app-logs guide

help:
	@echo "make images            build the five check images (once, needs Docker)"
	@echo "make setup             create the five local repos and the exercise branches"
	@echo "make gate REPO=trips   run the gate on your working copy (ALL=1 runs every proof)"
	@echo "make reset             rebuild everything from the seeds (EX=3 rebuilds one exercise)"
	@echo "make selftest          check that every exercise is rejected by the expected check"
	@echo "make doctor            show which runner and tools the gate will use"
	@echo "make app-up            build and start the app from your clones under work/"
	@echo "make app-check         drive the running app end to end and report what happened"
	@echo "make app-down          stop the app and remove its data (app-logs prints its logs)"
	@echo "make guide             open the interactive guide at http://localhost:8090"
	@echo "make forge-up          optional chapter: start a local Forgejo with the gate as a required status"
	@echo "make forge-check       wait for the gate to judge every pull request and verify the results"
	@echo "make forge-down        stop and remove the Forgejo chapter"

images:
	docker build -t assurance-lab-py images/py
	docker build -t assurance-lab-calm images/calm
	docker build -t assurance-lab-tla images/tla
	docker build -t assurance-lab-go images/go
	docker build -t assurance-lab-lean images/lean

setup:
	@$(PY) gate/lab.py setup

reset:
ifdef EX
	@$(PY) gate/lab.py reset-exercise $(EX)
else
	@$(PY) gate/lab.py setup --force
endif

gate:
	@$(PY) gate/lab.py gate $(REPO) $(if $(ALL),--all)

selftest:
	@$(PY) gate/lab.py selftest

doctor:
	@$(PY) gate/lab.py doctor

app-up:
	@$(PY) gate/app.py up

app-check:
	@$(PY) gate/app.py check

app-down:
	@$(PY) gate/app.py down

app-logs:
	@$(PY) gate/app.py logs

guide:
	@$(PY) gate/guide.py

forge-up:
	@$(PY) gate/forge.py up

forge-check:
	@$(PY) gate/forge.py check

forge-shots:
	@$(PY) gate/forge.py shots

forge-down:
	@$(PY) gate/forge.py down

# Only for running without Docker (LAB_RUNNER=native). You also need lake, trestle, data-dict and npx on PATH.
native-tools:
	mkdir -p .lab/tools
	curl -fsSL -o .lab/tools/tla2tools.jar https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar
