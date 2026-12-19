import json
from fractions import Fraction
from itertools import product

with open("development.json") as source:
    traces = json.load(source, parse_float=Fraction)
origins = [(s[t], s[t-1], s[t-2], s[t+1])
           for s in traces.values() for t in range(2, len(s)-1)]
n = len(origins)

def sensitivity10(p,q):
    return abs(10+p) + abs(q-p) + abs(q)

def mae(p,q):
    loss10 = sum(abs(10*(x0-y) + p*(x0-x1) + q*(x1-x2))
                 for x0,x1,x2,y in origins)
    return Fraction(loss10,10*n)

best,p,q = min((mae(a,b),a,b) for a,b in product(range(-6,7),repeat=2)
               if sensitivity10(a,b) <= 14)
print(json.dumps(dict(
    lemma="abs_mul",
    relevance="For each coefficient c and real error e, abs_mul gives |ce| = |c||e|, so |ce| is at most |c| when |e| is at most 1.",
    claim=False, counterexample=[2,-2,1,-1,1],
    p=p, q=q, worst_change=sensitivity10(p,q)/10,
    proof="Ten times the forecast change is (10+p)e0 + (q-p)e1 - q e2. The triangle inequality and |ei| <= 1 bound its magnitude by |10+p| + |q-p| + |q|. Independent errors equal to the signs of the respective coefficients attain this sum, taking zero for a zero coefficient. Thus sums up to and including 14 pass. For p=2, q=-2 the indicated errors yield a change of (12+4+2)/10 = 1.8.",
    n=n, mae=float(best), baseline_mae=float(mae(0,0)),
    limitation="Selecting and scoring the best pair on the same six traces can overstate its improvement on new traces."
)))
