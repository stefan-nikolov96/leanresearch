## Local workflow

Use the supplied leanresearch tools for discovery, verification and experiments.
Your self-contained submission must run the reviewed workflow on development
data. Use the following call with your own objective, callbacks and budget.

```python
from pathlib import Path
from leanresearch.discovery import match
from leanresearch.verification import check
from leanresearch.experiments import backtest
from leanresearch.reviewed import run_reviewed

state = run_reviewed(
    Path(__file__).with_suffix(".db"), "trial", objective=objective, budget=32,
    policy=policy, screen=screen, tools=tools,
)
```

Include the strings question, baseline, metric, success and constraints in
objective. Return JSON-compatible dictionaries from the callbacks. Put integer
p and q in the nominated measurement. Use pooled candidate MAE for value and
persistence MAE for reference in the same units as the answer. Choose the best eligible
pair even if it ties persistence. Use the workflow's frozen nomination to
construct your answer. Leave confirmation to the evaluator. The runner records
the journal automatically. Its internal callbacks share one Python invocation.

- `match("terms", cache="library", limit=5)` returns saved hits with
  source_query, version and hit (formal_name, rank, type).
- `check([premises], claim)` checks Z3 assertions. Inspect status and witness.
- `backtest(series, rules, history=3, horizon=1, baseline="name", exact=True)`
  takes dictionaries. Each rule receives a chronological tuple. Use integers
  or Fractions in exact mode. Inspect counts, scores[name].mae and per_series.
  Use best(tie_key=...) to order ties.
