PYTHON ?= python3
PY := .venv/bin/python

.PHONY: help setup doctor test verify benchmark check replay

help:
	@echo "make setup      Create .venv and install this checkout"
	@echo "make doctor     Inspect the local Python, package and Z3"
	@echo "make test       Run unit tests (optional TESTS=tests.test_discovery)"
	@echo "make verify     Exercise the installed CLI and export an evidence journal"
	@echo "make benchmark RESULTS=path [REVIEWS=file]  Grade collected A/B trials"
	@echo "make check      Run all offline checks used by CI"
	@echo "make replay RESULTS=path [REVIEWS=file]     Rerun trusted submissions"

setup:
	@test -x $(PY) || "$(PYTHON)" -m venv .venv
	$(PY) -m pip install -e .

doctor:
	@test -x $(PY) || { echo "Run make setup first" >&2; exit 1; }
	@$(PY) -B scripts/verify.py --doctor

test:
	$(PY) -m unittest -q $(TESTS)

verify:
	$(PY) scripts/verify.py

check: export LEANRESEARCH_OFFLINE = 1
check: doctor test verify

benchmark replay:
	@test -n "$(RESULTS)" || { echo "Set RESULTS to a collected A/B directory. See benchmarks/gauge/README.md" >&2; exit 1; }
	$(PY) -m benchmarks.gauge.evaluate --results "$(RESULTS)" $(if $(REVIEWS),--reviews "$(REVIEWS)") $(if $(filter replay,$@),--replay)
