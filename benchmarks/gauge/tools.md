# Local tools

This workspace also provides the leanresearch Python package. Use it for retrieval, checking and experiments, and save these three results in the local journal. No installation or network needed.

```python
from leanresearch.discovery import match
from leanresearch.verification import check
from leanresearch.experiments import backtest
from leanresearch.journal import Journal
import z3

matches = match("your terms", cache="library", limit=5)
# List of lexical matches over all saved hits. Each m has .source_query, .score
# and .hit with .formal_name, .rank, .type, .kind, .url. Try several terms if needed.
x = z3.Real("x")
result = check([x >= 0], x > 0)  # or mode="exists" for a witness
# Supply only Z3 BoolRefs. Status is proved/refuted, feasible/infeasible,
# inconsistent or unknown. .witness maps names to SMT strings when applicable.
# Both .premises_smt2 and .test_smt2 can be replayed.
experiment = backtest({"series1": [2,3,4,5]}, {"base": lambda w: w[-1]},
                      history=2, horizon=1, baseline="base")
# Give a dict of named pure functions. Each sees a chronological tuple, oldest first.
# .best() breaks ties lexicographically by label. Use your own tie ordering if needed.
# .counts is a dict by series. .scores[label].mae is pooled across all forecast origins.
journal = Journal("evidence.db")
journal.record("trial", "discovery", "question", matches)
journal.record("trial", "verification", "claim", result)
journal.record("trial", "experiment", "comparison", experiment)
```

Record your actual evidence in evidence.db under run "trial". Print the requested submission separately.
