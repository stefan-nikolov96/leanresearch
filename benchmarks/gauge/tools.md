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

Include the strings question, baseline, metric, success and constraints in
objective. Return JSON-compatible dictionaries from the callbacks. Put integer
p and q in the nominated measurement. Use pooled candidate MAE for value and
persistence MAE for reference in the same units as the answer. Choose among
pairs with `view["dossiers"][id]["assessment"]["eligible"]` at prioritization.
Apply the stated tie-break even if the best pair ties persistence. Use the frozen nomination to
construct your answer. Leave confirmation to the evaluator. The runner records
the journal automatically. Its internal callbacks share one Python invocation.

- Explain pooled MAE in the reconnaissance `metric_case`. Give each mechanism
  a stable `family` at formalization. Check `view["focus"]` during reviews.
  Keep the published metric, constraints and tie rule fixed.
- Implement `audit(stage, view)` separately from `policy` and `screen`. Use the
  supplied evidence to check the claim, design or measurement independently.
  Record the concrete comparison in `check` alongside `refs` when advancing.
  At evidence, assess the prediction separately from eligibility.
- Every nomination requires an audit at selection. Compare the strongest
  completed alternative in `view["alternatives"]`. Return its ID in `rival`
  and cite a field from its measurement in `refs`, such as
  `f"alternatives.{rival}.measurement.value"`. Use `rival=None` when no
  alternative exists. Report `counterevidence` and `scope` and answer any
  open concerns. Keep unseen performance out of this decision.
- In discovery return a `hypotheses` list with `id`, `observation` (a fact ID),
  `mechanism` and `prediction`. At prioritization select one with `next`,
  `reason`, `falsifier` and a short ordered `shortlist` starting with that ID.
  Reuse the remaining order by omitting the list until material evidence
  changes the choice or the list is empty. Finish explicitly.
- In this benchmark, `./step search` before submission is the only live search
  channel when enabled. The adapter above lets discovery replay the exact query
  offline in the graph. Use the resulting step and rank in discovery's
  `citations` list with `hypothesis`, `assumptions`, `impact` and `reason` so the workflow can bind it to the original source.
  Local keyword matching with `match("terms", cache="library", limit=5)` returns saved hits with
  source_query, version and hit (formal_name, rank, type).
- `check([premises], claim)` checks Z3 assertions. Use `z3.BoolVal(True)` or
  `z3.BoolVal(False)` for constant claims. Inspect status and witness.
- `backtest(series, rules, history=3, horizon=1, baseline="name", exact=True)`
  takes dictionaries. Each rule receives a chronological tuple. Use integers
  or Fractions in exact mode. Inspect counts, scores[name].mae and per_series.
  Use best(tie_key=...) to order ties.
