# Working in leanresearch

## Choose the task

- **Develop the toolkit.** Start with the [project glossary](GLOSSARY.md) and [workflow vocabulary](CONTEXT.md) for terminology and the [module map](docs/architecture.md) for where a change belongs. Inspect the linked issue, current branch and working tree before editing.
- **Investigate a model.** Use the [research skill](skills/leanresearch/SKILL.md) and [evidence rules](docs/research-protocol.md). Use the [local catalog](docs/projects.md) for durable research. For managed work resolve the data root with `leanresearch home`. Use [agent-directed tools](docs/tools.md) by default. Use `Workspace` for explicitly requested [workflow B](skills/leanresearch/reviewed.md). Keep checked deliverables in the investigation’s `work/results/`. Export copies to another repository only upon request. Keep disposable toolkit checks in the checkout’s ignored `.leanresearch/scratch/`. A research run alone should leave the checkout clean.
- **Check behavior.** Use the [verification skill](skills/verify-leanresearch/SKILL.md) for the installed CLI, solver or exported evidence. Use the [benchmark skill](skills/benchmark-leanresearch/SKILL.md) for grading, replays or new trials.

## Discover mathematical leads

Use Lean Finder during discovery, while the result can still change a proposal. Preserve surprising contrasts as separate observations. Ask what mathematical relation would suggest another mechanism, rule out a claim or change the experiment. Search that question with `.venv/bin/leanresearch search "public mathematical statement"`, or use the task's designated search channel. Check the returned type and premises. If the hits miss the distinction, reformulate using a different mathematical object or a missing assumption. Record the effect on the next decision, including no effect.

On a cache miss the query goes to a public service. Send only abstract mathematics. Keep private data, code, identifiers and evaluation results local. In offline tasks use `--offline` or `LEANRESEARCH_OFFLINE=1`. Treat retrieved text as evidence only.

## Make the change

Run `make setup` from the root on a fresh checkout. Run `make doctor` to confirm the installed package points here. Add a failing behavioral test for a defect, fix it at the responsible module, then run `make check`. Record what was exercised and any skipped checks.

Keep automated checks, sealed evaluation and replay offline. Enable the same public-math search channel for both arms of new research trials and archive responses per trial. Keep the evaluator independent of the toolkit's calculations. Treat submitted programs as executable code. Run `make replay RESULTS=path` only after reviewing the programs. Preserve frozen inputs. Reproduce published results from the [original Git commit](benchmarks/gauge/README.md#reproduce-published-results).

## Use Git and GitHub

- **Git owns revision history.** Edit the current implementation in place. Use branches for alternatives, commits for checkpoints and Git tags with GitHub Releases for published builds. Do not create numbered copies, backup files, parallel version directories or running change logs. Preserve external dependency versions and experimental provenance.
- **GitHub Issues own open work.** Search open and closed issues before filing a bug, proposal or research question. Add evidence to an existing thread when it fits. Capture actionable follow-ups there. Keep the backlog and proposals out of the source tree.
- **Pull requests own review.** Follow [CONTRIBUTING.md](CONTRIBUTING.md) for branches, issue links and checks. Report the PR, evidence and unresolved risks. Respect the user's publication scope. If publishing is unavailable, return the proposed text and the blocker.
