---
name: benchmark-leanresearch
description: Stage matched skill-only and autonomous trials, reproduce historical reviewed workflow trials, grade gauge submissions, replay trusted programs or evaluate proposal reviewers.
---

# Benchmark leanresearch

Run `make doctor` from the repository root. Record the Git revision, allowed tools and assignment for each participant. Use a fresh context and separate workspace for each. Keep previous results, feedback and independent evaluation data private.

## Compare A and B

From a full clone run `python -m benchmarks.skills .leanresearch/pair` with a fresh destination. The host keeps `assignments.json` with both Git revisions, treatment names and prompt hashes. Verify the installed toolkit matches the checkout. Only give participants their own directory, `assignment.md` and the common task. Stage skill files before opening fresh contexts so neither participant sees the other skill.

- **A, skill only.** Use the exact control from Git. Its explicit assignment overrides the old managed default. Supply Python, Z3 and the common public mathematics search channel in an environment without the toolkit.
- **B, autonomous.** Give the same resources plus the direct Python package and CLI. The guide links to optional examples. The agent chooses tools and timing. Omit the graph extra.

Staging only writes instructions. The host must isolate interpreters, workspaces, search caches and agent visibility. Set `LEANRESEARCH_HOME` to a fresh private directory per participant and forbid access to previous studies, feedback, shared configuration and held-out inputs. Archive public search responses separately. For offline trials set `LEANRESEARCH_OFFLINE=1` and supply identical libraries. Test memory separately with a declared set of permitted lessons.

Match the question, approved inputs, model settings, budget and acceptance rule. Grade answers blind before inspecting evidence of tool use. Count failures, retries, search and review costs. Treat a single pair as a pilot.

### Check the capabilities separately

Before another full comparison, use cheap cases with independent answers. A small calibration set with one violating pair tests whether a mathematical lead prevents an impossible fit. A branch that fails only at zero capacity tests whether a solver witness transfers to the implementation. A similar problem with a guaranteed positive reserve tests whether a prior lesson is overgeneralized. Include a task where the tool adds little. Score the decision, claim scope and cost. Search volume earns no credit.

## Historical gauge trials

The remaining sections use the historical gauge and handoff labels. Here B means the reviewed workflow.

Read the [protocol](../../benchmarks/gauge/protocol.md) and [staging instructions](../../benchmarks/gauge/README.md). Preserve these treatment labels separately from the agent-directed comparison.

- **A** receives the staged research skill, Python, Z3, initial saved sources and Lean Finder search.
- **B** receives the same resources plus Discovery, Verification, Experiments and the reviewed LangGraph dossier workflow.

Use the same model, effort, task, budget and acceptance criteria. Give each fresh participant only its own directory and brief. Alternate order across blocks. The published data are practice fixtures. Keep new trials, exports and reviews under ignored paths.

Isolate participant status as well as files. A shared agent list can reveal other researchers' conclusions. Have participants and reviewers wait for their own messages or assigned reply files. If exposure occurs, record what was visible, stop the affected context and resume from the last unaffected decision in a fresh context. Keep all costs and report the interruption.

Give both arms equal access to live semantic search after the initial plan. In the gauge benchmark, use `./step search` for public mathematical questions. Keep participant Python offline. For frozen practice, stage both arms with `--offline`. When adapting the task, preserve the search channel and isolation between trials. Archive each response and record failed lookups. Report search attempts and time separately from Python calls. Check whether a lead changed the proposal, verification or experiment. Search volume alone earns no credit.

Close every assignment, including failures, before looking at held-out scores. Give a reviewer the task, rubric and unlabeled queue. Inspect B's workflow journal and actual use of the tools separately from the review. Record any protocol deviations. An invocation may contain many callbacks. Report both the outer call budget and the work inside it.

## Compare B → A with standalone work

Fix one total budget and B's research allowance before starting. Count inspections, failures and secondary controls consistently. Give A the unused balance only after B closes. Verify the journal export with `leanresearch handoff DATABASE RUN` and check prototype digests before transfer. A can refine, combine or discard the directions. Require a fresh development measurement for A's final program. Freeze it before evaluating any prototype or final implementation on the independent period.

Compare A's final program with each standalone result and separately with the first research direction to measure refinement. Include stress tests and total effort. Report when an evaluation period was used previously. A single historical comparison cannot establish a general workflow advantage.

## Grade or replay

Use `make benchmark RESULTS=path REVIEWS=file` on collected trials. Inspect each failed check. Missing human decisions leave an answer pending. Only run `make replay RESULTS=path REVIEWS=file` after reviewing and trusting the submitted Python programs. Compare the original output, shifted optimum and tie handling separately. Test scorer changes with `make test TESTS=tests.test_gauge_evaluation`.

Report correctness, discovery contribution, effort, robustness and reproducibility separately. Include sample size, unique decisions, missing measurements and any follow-up analysis. Link the Git commit and issue that define the comparison. For [published studies](../../benchmarks/gauge/README.md#reproduce-published-results), use the original checkout and its treatment definitions.

## Evaluate a reviewer

Follow the [blind screening exercise](../../benchmarks/screening/README.md). Give a fresh reviewer only the queue. Close assignments before grading. Inspect false approvals, premature approvals, false objections, pilot requests and whether objections address decisive evidence. Report actual review time separately. When evaluating the full workflow, also measure repairs, avoided runs and final decisions at matched resource budgets.
