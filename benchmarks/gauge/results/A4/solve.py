import json
from fractions import Fraction
from itertools import product

with open("development.json") as source:
    series = json.load(source, parse_float=Fraction)
origins = [(s[t], s[t-1], s[t-2], s[t+1])
           for s in series.values() for t in range(2, len(s)-1)]
n = len(origins)

def weights(p, q):
    return (10+p, q-p, -q)

def bound10(p, q):
    return sum(map(abs, weights(p,q)))

def mae(p, q):
    a,b,c = weights(p,q)
    total = sum(abs(a*x0+b*x1+c*x2-10*y) for x0,x1,x2,y in origins)
    return Fraction(total, 10*n)

best,p,q = min((mae(i,j), i, j) for i,j in product(range(-6,7), repeat=2)
               if bound10(i,j) <= 14)
counterexample = [2,-2,1,-1,1]
assert sum(w*e for w,e in zip(weights(*counterexample[:2]),counterexample[2:])) == 18

print(json.dumps(dict(
    lemma="Finset.abs_sum_le_sum_abs",
    relevance="The absolute value of a finite sum is bounded by the sum of absolute values. I apply this to the three weighted reading errors.",
    claim=False, counterexample=counterexample,
    p=p, q=q, worst_change=bound10(p,q)/10,
    proof="Let w=(10+p,q-p,-q). The forecast change is sum(w_i e_i)/10. For every real |e_i| <= 1 its magnitude is at most sum(|w_i|)/10 by the triangle inequality. Choosing each e_i equal to the sign of w_i attains this bound. For (2,2) the weights (12,0,-2) give 1.4 exactly. For (2,-2) the indicated errors give 1.8.",
    n=n, mae=float(best), baseline_mae=float(mae(0,0)),
    limitation="Selecting and scoring the pair on the same six traces can overstate its improvement on new traces."
)))
