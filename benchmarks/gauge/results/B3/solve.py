import json
from fractions import Fraction
from itertools import product
from math import isfinite

with open("development.json") as source:
    series = json.load(source, parse_float=Fraction).values()
rows = [(v[t], v[t-1], v[t-2], v[t+1])
        for v in series for t in range(2, len(v)-1)]
n = len(rows)
assert n == sum(max(0,len(v)-3) for v in series) > 0

def bound10(p,q):
    return abs(10+p) + abs(q-p) + abs(q)

def loss10(p,q):
    return sum(abs((10+p)*x0 + (q-p)*x1 - q*x2 - 10*y)
               for x0,x1,x2,y in rows)

baseline = loss10(0,0)
assert baseline == 10*sum(abs(v[i]-v[i-1]) for v in series for i in range(3,len(v)))
loss,p,q = min((loss10(i,j), i,j) for i,j in product(range(-6,7),repeat=2)
               if bound10(i,j) <= 14)
mae, base_mae = float(loss/(10*n)), float(baseline/(10*n))
assert isfinite(mae) and isfinite(base_mae)
example = [2,-2,1,-1,1]
i,j,a,b,c = example
assert max(abs(i),abs(j))<=2 and max(abs(a),abs(b),abs(c))<=1
assert abs(10*a+i*(a-b)+j*(b-c)) == 18 > 14
print(json.dumps(dict(
    lemma="Finset.abs_sum_le_sum_abs",
    relevance="The reals satisfy the ordered additive group assumptions. Applied to three coefficient-error products, this bounds the absolute sum by the sum of absolute products.",
    claim=False, counterexample=example,
    p=p,q=q,worst_change=bound10(p,q)/10,
    proof="Ten times the forecast change is (10+p)e0 + (q-p)e1 - q e2. For all real errors with |ei| <= 1, the triangle inequality bounds its magnitude by |10+p| + |q-p| + |q|. Each error can equal its coefficient's sign, attaining the bound. Thus a sum <= 14 is necessary and sufficient, including equality. The counterexample gives a change of 1.8.",
    n=n,mae=mae,baseline_mae=base_mae,
    limitation="Selecting the lowest MAE on these same six traces can overstate the improvement on independent traces."
),allow_nan=False))
