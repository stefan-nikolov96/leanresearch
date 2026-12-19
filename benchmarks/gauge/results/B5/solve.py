import json
from fractions import Fraction
from itertools import product
from pathlib import Path

lemma = "Finset.abs_sum_le_sum_abs"
assert any(h["formal_name"] == lemma for path in Path("library").glob("*.json")
           for h in json.loads(path.read_text())["hits"])
traces = json.loads(Path("development.json").read_text(), parse_float=Fraction)
rows = [(v[t], v[t-1], v[t-2], v[t+1])
        for v in traces.values() for t in range(2, len(v)-1)]
n = len(rows)
assert n == sum(max(0,len(v)-3) for v in traces.values()) == 246

def forecast(p, q, x0, x1, x2):
    return x0 + Fraction(p,10)*(x0-x1) + Fraction(q,10)*(x1-x2)

def worst(p, q):
    return Fraction(abs(10+p)+abs(q-p)+abs(q),10)

def mae(p, q):
    return sum(abs(forecast(p,q,x0,x1,x2)-y) for x0,x1,x2,y in rows)/n

limit = Fraction(14,10)
witness = [2,-2,1,-1,1]
assert forecast(*witness) == Fraction(18,10) > limit
baseline = mae(0,0)
assert baseline == sum(abs(b-a) for v in traces.values() for a,b in zip(v[2:],v[3:]))/n
score,p,q = min((mae(i,j), i,j) for i,j in product(range(-6,7), repeat=2)
                if worst(i,j) <= limit)
print(json.dumps(dict(
    lemma=lemma,
    relevance="The finite-sum triangle inequality applies to the ordered additive group of reals. Apply it to the three products of coefficients and input errors.",
    claim=False, counterexample=witness,
    p=p, q=q, worst_change=float(worst(p,q)),
    proof="The change is ((10+p)e0 + (q-p)e1 - q e2)/10. For every real |ei| <= 1, the triangle inequality bounds its magnitude by (|10+p|+|q-p|+|q|)/10. Choosing each error to match its coefficient's sign attains this bound. For (2,-2), errors (1,-1,1) give 1.8 > 1.4. For (2,2), the sharp bound is (12+0+2)/10 = 1.4, which is allowed.",
    n=n, mae=float(score), baseline_mae=float(baseline),
    limitation="Selection and scoring used the same six traces, so the apparent gain could be optimistic. Check it against persistence on independent future traces."
), allow_nan=False))
