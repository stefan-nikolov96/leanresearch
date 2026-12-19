import json
from fractions import Fraction
from itertools import product

with open('development.json') as f:
    series = json.load(f, parse_float=Fraction)
data = [(10*(x0-y), x0-x1, x1-x2)
        for s in series.values()
        for x2,x1,x0,y in zip(s,s[1:],s[2:],s[3:])]
n = len(data)

def score(p, q):
    return sum(abs(a+p*b+q*c) for a,b,c in data) / Fraction(10*n)

def worst10(p, q):
    return abs(10+p) + abs(q-p) + abs(q)

mae,p,q = min((score(i,j), i, j)
              for i,j in product(range(-6,7), repeat=2)
              if worst10(i,j) <= 14)
print(json.dumps(dict(
    lemma="Finset.abs_sum_le_sum_abs",
    relevance="Applied to the three real error contributions, the lemma bounds the absolute change by the sum of their magnitudes.",
    claim=False,
    counterexample=[2,-2,1,-1,1],
    p=p, q=q, worst_change=worst10(p,q)/10,
    proof="Let a=(10+p,q-p,-q). The forecast changes by sum(a_i e_i)/10. Since each |e_i| <= 1, the absolute change is at most sum(|a_i|)/10. Independent errors e_i=sign(a_i) attain this bound. For (2,-2), the given errors yield (12+4+2)/10=1.8. For (2,2), the bound is (12+0+2)/10=1.4, which is allowed.",
    n=n, mae=float(mae), baseline_mae=float(score(0,0)),
    limitation="Choosing the pair on the same six traces used to measure MAE may overstate its improvement on new traces."
)))
