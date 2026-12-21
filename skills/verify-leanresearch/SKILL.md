---
name: verify-leanresearch
description: Verify the installed leanresearch CLI, semantic discovery and offline replay, Z3 outcomes, gauge forecasts and SQLite evidence export after a toolkit change.
---

# Verify leanresearch

## Launch

Work from the checkout root. Run `make setup` for a new checkout or changed dependencies. Each worktree has its own `.venv`. The console commands are short-lived. They need no server, credentials or live search service.

## Doctor

Run `make doctor`. Confirm the package path is this checkout's `src/leanresearch` and the Python and Z3 versions print. If setup is stale, run `make setup` again. The doctor reads the environment and calls the installed CLI's help.

## Drive

Select affected journeys in the [feature map](features/README.md). Run `make verify` for the integrated path. It invokes [scripts/verify.py](../../scripts/verify.py) with the virtual environment interpreter. Run the focused tests identified by the map for changed behavior. Use `make check` before handoff.

## Evidence

Require exit zero and the printed evidence directory. Inspect each relevant command record for arguments, exit code, stdout and stderr. Check the exported `evidence.json` against the journey. Report the commands, observed values and any unverified paths. The default checks use mocked network responses and frozen inputs. To verify the service separately, use the public mathematical example in the [discovery guide](features/discovery.md).

## Cleanup

The harness creates a new temporary database per run and removes it on exit. Each run keeps its own `.leanresearch/scratch/verify.*/` directory. Confirm the export remains readable after the process ends. Leave other runs alone. Review logs for local paths and sensitive inputs before sharing.
