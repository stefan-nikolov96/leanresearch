---
name: benchmark-leanresearch
description: Stage matched skill and reviewed workflow trials, grade gauge submissions, replay trusted programs or evaluate proposal reviewers.
---

# Benchmark leanresearch

Run `make doctor` from the repository root. Read the [protocol](../../benchmarks/gauge/protocol.md) and [staging instructions](../../benchmarks/gauge/README.md).

## Compare A and B

- **A** receives the current research skill, Python, Z3 and the local mathematical sources.
- **B** receives the same resources plus Discovery, Verification, Experiments and the reviewed LangGraph dossier workflow.

Use the same model, effort, task, budget and acceptance criteria. Give each fresh participant only its own directory and brief. Alternate order across blocks. The published data are practice fixtures. Keep new trials, exports and reviews under ignored paths.

Close every assignment, including failures, before looking at held-out scores. Give a reviewer the task, rubric and unlabeled queue. Inspect B's workflow journal and actual use of the tools separately from the review. Record any protocol deviations. An invocation may contain many callbacks. Report both the outer call budget and the work inside it.

## Grade or replay

Use `make benchmark RESULTS=path REVIEWS=file` on collected trials. Inspect each failed check. Missing human decisions leave an answer pending. Only run `make replay RESULTS=path REVIEWS=file` after reviewing and trusting the submitted Python programs. Compare the original output, shifted optimum and tie handling separately. Test scorer changes with `make test TESTS=tests.test_gauge_evaluation`.

Report correctness, discovery contribution, effort, robustness and reproducibility separately. Include sample size, unique decisions, missing measurements and any follow-up analysis. Link the Git commit and issue that define the comparison. For [published studies](../../benchmarks/gauge/README.md#reproduce-published-results), use the original checkout and its treatment definitions.

## Evaluate a reviewer

Follow the [blind screening exercise](../../benchmarks/screening/README.md). Give a fresh reviewer only the queue. Close assignments before grading. Inspect false approvals, premature approvals, false objections, pilot requests and whether objections address decisive evidence. Report actual review time separately. When evaluating the full workflow, also measure repairs, avoided runs and final decisions at matched resource budgets.
