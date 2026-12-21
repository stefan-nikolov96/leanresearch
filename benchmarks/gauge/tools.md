## Local workflow

Use the supplied leanresearch tools for discovery, verification and experiments.
Your self-contained submission must run the reviewed workflow on development
data. Use the following call with your own objective and callbacks.

```python
from pathlib import Path
from leanresearch.discovery import match, search
from leanresearch.verification import check
from leanresearch.experiments import backtest
from leanresearch.reviewed import run_reviewed

# Use the trial's own saved results for all graph lookups.
tools["search"] = lambda query: search(query, cache="library", online=False)
state = run_reviewed(
    Path(__file__).with_suffix(".db"), "trial", objective=objective,
    policy=policy, screen=screen, audit=audit, tools=tools,
)
```

Return JSON-compatible dictionaries. Fix objective strings `question`,
`baseline`, `metric`, `success` and `constraints`. Optional
`objective["criteria"]` entries have field, op and numeric threshold.
Leave confirmation to the evaluator. Callbacks run inside one Python invocation.

### Decisions

Implement `policy(phase, view)`. Use the callback reference for special cases.

- `reconnaissance` returns a `facts` map, separate `interpretations` list
  and `metric_case` with why, blind_spot and alternative.
- `discover` returns `hypotheses` with id, observation (fact ID), mechanism
  and prediction. Before proposing, consider `search` with observation,
  decision and a public mathematical query already retrieved by `./step search`.
  Inspect `view["searches"]` and cite the original step, rank and assumptions.
- `prioritize` chooses `next` with a reason, falsifier and ordered shortlist
  of IDs headed by that choice. Reuse the remaining order until evidence
  changes priorities. Include `formalization` with domain, claim, stable
  family and either verification arguments or an empirical justification.
  Alternatively return it at `formalize`. For a ready empirical test include
  `design` alongside formalization. Otherwise return it at `design` after
  review. Include protocol, control and experiment keyword inputs.
- To finish, return next="finish", reason and nomination among
  `view["dossiers"][id]["assessment"]["eligible"]` candidates.
  Apply the tie rule even against persistence. Use the frozen nomination.

Register `experiment(**inputs)` and `measure(view)`, plus `verification(**kwargs)`
for any required check. Alongside the solver mode and status, return a
`checked` object with the exact `claim` and `domain` generated from the
verified parameters. Measure `view["result"]` with the fixed metric and
baseline. Return metric, baseline, integer p and q, pooled candidate MAE as
value, persistence MAE as reference, and boolean meets_rule.

### Review

Implement `screen(stage, view)` and a separate `audit(stage, view)`. Use
`view["focus"]`. For approval return level=0, a concrete check and dotted refs.
Cite the observation and claim or verification status at hypothesis, claim
and inputs at experiment, and all three at a combined plan. At evidence
cite objective.metric and measurement.value and classify prediction as
supported, refuted or unresolved. For `audit("selection", view)` cite
objective.success and measurement.value, name the strongest completed rival
(null if none), cite alternatives.ID.measurement.value when present, and
give counterevidence and scope. Address open concerns. For each entry in
`view["requirements"]` return a finding under the same key in `checks`.
Supply the exact `statement`, boolean `passed`, a concrete `check` and
`refs`. Cite measurement.value and measurement.reference for acceptance
and design.protocol with design.inputs for implementation. Block a failed
condition. Read the full
reference for objections, uncertain outcomes, diagnostics and repairs.

- `check([premises], claim)` checks Z3 assertions. Use `z3.BoolVal(True)` or
  `z3.BoolVal(False)` for constant claims. Inspect status and witness.
- `backtest(series, rules, history=3, horizon=1, baseline="name", exact=True)`
  takes dictionaries. Each rule receives a chronological tuple. Use integers
  or Fractions in exact mode. Inspect counts, scores[name].mae and per_series.
  Use best(tie_key=...) to order ties.
