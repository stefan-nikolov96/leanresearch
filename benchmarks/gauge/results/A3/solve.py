import json
from fractions import Fraction

with open('development.json') as file:
    series = json.load(file, parse_float=Fraction)
rows = [(x0-y, x0-x1, x1-x2) for v in series.values()
        for x2,x1,x0,y in zip(v,v[1:],v[2:],v[3:])]
n = len(rows)

def total10(p,q):
    return sum(abs(10*a+p*b+q*c) for a,b,c in rows)

def bound10(p,q):
    return abs(10+p)+abs(q-p)+abs(q)

grid = range(-6,7)
score,p,q = min((total10(i,j),i,j) for i in grid for j in grid
                if bound10(i,j) <= 14)
assert bound10(2,-2) == 18

print(json.dumps(dict(
    lemma='Finset.abs_sum_le_sum_abs',
    relevance='The absolute value of a finite sum is bounded by the sum of absolute values. Apply it to the three weighted error terms after collecting each reading once.',
    claim=False, counterexample=[2,-2,1,-1,1],
    p=p, q=q, worst_change=bound10(p,q)/10,
    proof='Ten times the forecast change equals (10+p)e0 + (q-p)e1 - q e2. Each real error has magnitude at most one, so the absolute change is at most (|10+p|+|q-p|+|q|)/10. Choosing each error to match the sign of its coefficient attains the bound, with zero allowed for a zero coefficient. Thus the numerator must be at most 14. For (2,-2) the given errors yield (12+4+2)/10 = 1.8.',
    n=n, mae=float(score/(10*n)), baseline_mae=float(total10(0,0)/(10*n)),
    limitation='Selecting and evaluating the pair on the same six traces can overstate its improvement on new traces.'
)))
