---
name: benchmark-leanresearch
description: Grade leanresearch gauge submissions, replay trusted programs, investigate score drift or stage a matched comparison of research workflows.
---

# Benchmark leanresearch

Run `make doctor` from the repository root. Choose the smallest operation that answers the question.

## Evaluate a reviewer

For a single screening pass, follow the [blind screening exercise](../../benchmarks/screening/README.md).
Give a fresh reviewer only the queue. Close assignments before grading. Inspect
false approvals, premature approvals, false objections, pilot requests and
whether the objections address the decisive evidence. Report actual review
time separately. To evaluate the full loop, also measure repairs, avoided runs
and final decisions at matched resource budgets.

## Inspect stored evidence

Run `make benchmark`. It grades the six [calibration](../../benchmarks/gauge_calibration/README.md) runs and the 15 [pilot](../../benchmarks/gauge/README.md) runs. Expect `pending_replay` without executing any submission. Inspect failed checks individually. `pending_review` requires a review of the current answer. Use `make test TESTS=tests.test_gauge_calibration` when changing the evaluator.

## Reproduce a published result

Review the Python submissions first. The runner executes arbitrary participant code with local privileges. For trusted inputs run `make replay`. Inspect the newly printed `.leanresearch/replay.*/` directory. Require the calibration summary, pilot audit and progress JSON to match the committed evidence. Check the original output, shifted optimum and tie handling separately. Investigate differences before changing a fixture.

## Compare new runs

Read the [protocol](../../benchmarks/gauge_calibration/protocol.md) and [staging instructions](../../benchmarks/gauge_calibration/README.md#stage-a-practice-block). Fix the task, budget, outcomes and withheld inputs before launch. Give each fresh participant only its own brief and workspace. Published traces are practice material.

Close all assignments, including failures, before opening evaluation data. Give the reviewer the task, rubric and unlabeled queue. Keep working directories, exports and reviews for new trials outside tracked paths. Never replace published trials to accommodate new scoring.

Report correctness, discovery contribution, effort, robustness and reproducibility separately. Include sample size, unique decisions, missing measurements and any follow-up analysis. Link the Git commit and issue that define the comparison.
