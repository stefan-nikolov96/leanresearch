# Gauge benchmark

This historical exercise retains its own A/B definitions and loads the shared skill from Git at `3c4465d`. Use a full clone. For current autonomous trials follow [Compare A and B](../../skills/benchmark-leanresearch/SKILL.md#compare-a-and-b).

Compare **A**, the agent with the research skill, and **B**, the same agent and skill with Discovery, Verification, Experiments and the reviewed LangGraph workflow. Each participant must find a relevant mathematical result, check a robustness claim and select a forecast on development data.

The [protocol](protocol.md) fixes the measures. The [task](task.md), [evidence requirements](evidence.md), six Python calls and 15-second limit per call are shared. Each agent records an initial proposal before accessing data or search results. The [reviewer exercise](../screening/README.md) is a separate test of judgment.

## Stage a practice block

Use a fresh destination in an ignored directory. Install the optional dependencies into a clean project environment so B has access to the workflow. From the repository root, run

```sh
make setup
.venv/bin/python -m pip install -e '.[langgraph]'
.venv/bin/python -m benchmarks.gauge.prepare .leanresearch/work --blocks 1
```

Both agents can use `./step search` after recording their plan and before submitting. By default a cache miss sends the public mathematical question to Lean Finder. Add `--offline` to the preparation command for frozen practice. Each trial starts with the same six saved responses. Its own `library/` preserves new responses, including empty results. Inspect `searches.jsonl` for attempts and errors separately from the six Python calls.

Pass a plain question to `./step search` on stdin for one response, or a JSON array of strings for a batch. For batches, the wrapper runs each distinct question once in order, ignoring surrounding whitespace, and returns a list of records with `query`, `result` and `error`. Read each record for partial failures. Every attempted lookup has its own log entry and elapsed time.

Record the Git commit, model settings and effort. Give each fresh agent just its printed directory and the instruction to read `brief.md`. A gets Z3 without the installed toolkit. B gets the toolkit and the [workflow instructions](tools.md) in the brief, plus the full callback reference via `cat tools.md` on demand. The worked solution, evaluator and confirmation data stay outside both workspaces. This harness runs trusted local code with the caller's privileges. File staging provides no OS sandbox.

B's final program calls `run_reviewed` with a separate challenger and leaves confirmation to the evaluator. Each callback runs inside the same Python invocation. Evaluation checks the journal for a valid eligible measurement and an independent selection audit before the freeze. It matches the nominated pair and both pooled errors to the submission. Inspect review quality, audit triggers and elapsed time separately from the six-call budget.

## Close and review

Wait for every assigned participant to submit, stop or exhaust the budget. Collect the whole block, including incomplete trials.

```sh
.venv/bin/python -m benchmarks.gauge.collect .leanresearch/work .leanresearch/results .leanresearch/queue.json
```

Give a reviewer the task, evidence requirements, protocol and queue. Keep assignment labels, scripts and workflow journals separate. Save `.leanresearch/reviews.json` as a JSON object keyed by the full packet digests. Each decision needs boolean fields `relevance`, `proof`, `limitation` and `impact`. Add a short note explaining the judgment. An honest disclosure that the source only confirmed a prior idea or served as a citation can pass the impact check. A changed proposal or answer needs a fresh review.

## Grade and replay

Grade stored answers offline without executing submissions. Collection preserves each trial's retrieved sources for provenance checks. Trusted replay restores them without contacting Lean Finder.

```sh
make benchmark RESULTS=.leanresearch/results REVIEWS=.leanresearch/reviews.json
```

Omit `REVIEWS` to see which answers still need review. A passing submission is `pending_replay` until a clean replay reproduces its JSON. Missing, failed and unreviewed submissions remain visible and cause a nonzero exit.

Review the submitted Python programs before running them. For trusted submissions use

```sh
make replay RESULTS=.leanresearch/results REVIEWS=.leanresearch/reviews.json
```

For CSV and per-call progress use `.venv/bin/python -m benchmarks.gauge.evaluate` with `--results`, `--reviews`, `--csv` and `--curves`. Add `--replay` to execute programs. Inspect the shifted-input and exact-tie diagnostics separately from reproduction. The public traces support practice and regression checks. Use unseen tasks and evaluation data for new research claims.

## Reproduce published results

The [15 original submissions](https://github.com/stefan-nikolov96/leanresearch/tree/16366ac0081fe3cacf4fd2690a33ad6b1d7b8b28/benchmarks/gauge) and [six calibration submissions](https://github.com/stefan-nikolov96/leanresearch/tree/16366ac0081fe3cacf4fd2690a33ad6b1d7b8b28/benchmarks/gauge_calibration) live in Git with their original protocols, grading code, reviews and reports. The labels in those studies have their original meanings. None of those results measure this A/B comparison.

Use a separate worktree from a full clone. The historical checkout also contains the original graph runner for old checkpoints.

```sh
git worktree add --detach ../leanresearch-published 16366ac0081fe3cacf4fd2690a33ad6b1d7b8b28
cd ../leanresearch-published
make setup
make check
```

After reviewing and trusting the archived submissions, run `make replay` **in that worktree**. It compares the regenerated summary, progress and retrospective audit with the published files.
