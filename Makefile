# Assurance lab. Run make help for the list.
PY ?= python3
.PHONY: help images setup reset gate selftest doctor native-tools

help:
	@echo "make images            build the five check images (once, needs Docker)"
	@echo "make setup             create the five local repos and the exercise branches"
	@echo "make gate REPO=trips   run the gate on your working copy (ALL=1 runs every proof)"
	@echo "make reset             rebuild everything from the seeds (EX=3 rebuilds one exercise)"
	@echo "make selftest          check that every exercise is rejected by the expected check"
	@echo "make doctor            show which runner and tools the gate will use"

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

# Only for running without Docker (LAB_RUNNER=native). You also need lake, trestle, data-dict and npx on PATH.
native-tools:
	mkdir -p .lab/tools
	curl -fsSL -o .lab/tools/tla2tools.jar https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar
