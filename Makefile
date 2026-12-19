PYTHON ?= python3
PY := .venv/bin/python
CALIBRATION := benchmarks.gauge_calibration.evaluate

.PHONY: help setup doctor test verify benchmark check replay

help:
	@echo "make setup      Create .venv and install this checkout"
	@echo "make doctor     Inspect the local Python, package and Z3"
	@echo "make test       Run unit tests (optional TESTS=tests.test_discovery)"
	@echo "make verify     Exercise the installed CLI and export an evidence journal"
	@echo "make benchmark  Grade stored answers without executing submissions"
	@echo "make check      Run all offline checks used by CI"
	@echo "make replay     Execute trusted submissions and compare published results"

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

benchmark:
	$(PY) -m $(CALIBRATION)
	$(PY) -m $(CALIBRATION) --pilot

check: doctor test verify benchmark

replay:
	@set -eu; \
	mkdir -p .leanresearch; \
	out=$$(mktemp -d .leanresearch/replay.XXXXXXXX); \
	echo "Replay evidence in $$out"; \
	$(PY) -m $(CALIBRATION) --replay --csv "$$out/summary.csv" --curves "$$out/progress.json"; \
	$(PY) -m $(CALIBRATION) --pilot --replay --csv "$$out/pilot_audit.csv"; \
	for name in summary.csv progress.json pilot_audit.csv; do \
		cmp "benchmarks/gauge_calibration/$$name" "$$out/$$name"; \
	done; \
	echo "Calibration, pilot audit and progress match the published evidence."
