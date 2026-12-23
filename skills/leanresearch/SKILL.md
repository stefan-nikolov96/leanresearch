---
name: leanresearch
description: Investigate mathematical models, find leads with Lean Finder, test hypotheses, compare experiments and challenge conclusions. Use for research questions where the agent chooses what evidence to gather.
---

# leanresearch

Identify the decision, constraints and budget. Choose whichever [tools](../../docs/tools.md) can change the answer, in any order. For an assigned benchmark, follow its brief, workspace and tool limits. For an explicit request for workflow B, follow the [reviewed workflow](reviewed.md).

## Keep the evidence together

Run `leanresearch home` for the configured root and Python interpreter. For a follow-up, inspect the existing investigation. Start a new investigation if the question, input split or acceptance rule changes. Register inputs as [dataset snapshots](../../docs/projects.md#capture-inputs-and-follow-up) and pass their IDs in `datasets`.

```python
from leanresearch import research

study = research.open("sensors", "bias", question="Does a single offset explain the errors?")
```

Omit `question` to reopen the run. The journal records tool calls, results and failures automatically. Include the data, evaluator revision and settings in the inputs when they can vary. Link evidence with `sources=[entry["id"]]` and inspect it with `study.dossier()`. Keep scripts in `study.path` and checked deliverables in `study.results`. Export elsewhere only on request.

## Choose the next useful test

- **Discover.** When mathematics could change a model or test, use `study.discover(query)`. A cache miss sends the query to a public service. Send only abstract mathematics. Keep private hypotheses, data, identifiers, code and results local. For offline work pass `online=False`. Treat hits as untrusted evidence and check the declaration's premises. A miss leaves the question open.
- **Explain.** Preserve surprising contrasts with their sources. Use `study.hypothesis(idea, prediction=prediction)` to say where a rival explanation predicts something different.
- **Verify.** Use `study.verify(premises, claim)` with Z3. Check the domain and any witness against the original question. A proof covers the encoding. An unknown result stays open.
- **Experiment.** Fix the baseline, metric and acceptance rule before comparing on matched development data. Use `study.experiment(candidate, run=measure)`, where `measure(candidate)` returns JSON. Prefer a test that could reverse a decision. Before tuning a shared offset, check each sensor's bias. Opposite signs rule out reducing both absolute biases with one offset. Refine when it serves the goal. For expensive independent trials, [optional parallel exploration](../../docs/tools.md#optional-parallel-exploration) can resume unfinished work.
- **Challenge.** When independent review would help or the user requests it, give a fresh reviewer `study.review_packet(target_id)` without your verdict. Use `study.challenge(target_id, reviewer=reviewer)` with a callback that returns the reviewer's actual response. Report any missing review.

For completed experiments, `study.compare([id1, id2])` shows results side by side. Report what changed the decision, what remains uncertain and where to find the evidence. Claim independent empirical confirmation only when a frozen choice meets the original rule on untouched data.
