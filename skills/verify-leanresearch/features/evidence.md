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

## Check a reviewed run with LangGraph

Follow the [offline example](../../../docs/reviewed.md#try-it-offline). In the paused journal, look for two `new_family` audits and a `nomination` audit before the selection record. The last audit should show full coverage, rival `one` and a claim limited to pooled MAE. Resume and verify confirmation runs once.

## Gotchas

An empty event list can mean the run identifier is unknown. A missing database produces a command error. The export can include prompts and solver inputs.
