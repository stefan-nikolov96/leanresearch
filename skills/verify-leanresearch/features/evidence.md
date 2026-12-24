# Evidence export

Recover the records from a completed investigation using its run identifier.

## Sub-features

- SQLite persistence, ordered JSON export and filtering by run.

## How to get to it (user POV)

Use `Journal.record` and `Journal.entries` in Python or `.venv/bin/leanresearch evidence DATABASE RUN_ID`.

## Driving it with make verify

Preconditions include a writable temporary directory.

- Run `make verify`. Match the run identifier in `gauge.json` to the separate CLI invocation in `export.json` and all six events in `evidence.json`.
- Check that the exported journal survives after the temporary database is gone. Run `make test TESTS=tests.test_experiments` for journal isolation and exact fraction round trips.
- Inspect `recall.json` and `compare.json`. The two experiment hits should give `base` and `trial` in order. Expect a loss change of −1 (−25%) and one sensitivity pair. Run `make test TESTS="tests.test_memory tests.test_recall tests.test_comparison tests.test_capability_cli"` for project boundaries, stale sources, mismatched conditions and paired reversals.

## Check the research catalog

Check that `catalog.json` lists the demo run under the sensitivity investigation. Use `make test TESTS="tests.test_projects tests.test_project_cli tests.test_handoff"` to cover the [local project commands](../../../docs/projects.md). Verify that a linked investigation preserves its original files, a missing journal stays missing and changing a registered snapshot makes the check fail. Use `leanresearch project check PROJECT` on a trusted local project. It verifies references without running submissions.

## Check a reviewed run with LangGraph

Follow the [offline example](../../../docs/reviewed.md#try-it-offline). In the paused journal, look for two `new_family` audits and a `nomination` audit before the selection record. The last audit should show full coverage, rival `one` and a claim limited to pooled MAE. Run `leanresearch solution DATABASE RUN` while paused and expect a nonzero exit with empty stdout. Resume and verify confirmation runs once. Retry the export and compare it with `result["solution"]`. Expect the frozen candidate, the two gauge regressions and references to the original experiment and latest measurement. Check that the private confirmation payload is absent. Compare the checked claim and domain with the formalization and check the cited findings for acceptance, constraints and implementation. An unsupported change to acceptance must prevent confirmation. Changing only the displayed bound must block that candidate before an experiment.

Run `python -m examples.direct_evidence` offline. Expect both a proof and a computation to establish the maximum area of 25 with independent enumeration. Confirm the direct proposals reference the verification step and omit experiment and measurement steps.

## Gotchas

An empty event list can mean the run identifier is unknown. A missing database produces a command error. The export can include prompts and solver inputs.
