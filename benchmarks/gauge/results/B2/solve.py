import json, math
from fractions import Fraction
from itertools import product

with open('development.json') as stream:
    series = json.load(stream, parse_float=Fraction)
rows = [(v[t], v[t-1], v[t-2], v[t+1])
        for v in series.values() for t in range(2,len(v)-1)]
n = len(rows)
assert n == sum(max(0,len(v)-3) for v in series.values()) > 0
assert all(math.isfinite(x) for v in series.values() for x in v)

def forecast(x0,x1,x2,p,q):
    return x0 + Fraction(p,10)*(x0-x1) + Fraction(q,10)*(x1-x2)

def worst10(p,q):
    return abs(10+p)+abs(q-p)+abs(q)

def mae(p,q):
    return sum(abs(forecast(a,b,c,p,q)-y) for a,b,c,y in rows)/n

baseline = mae(0,0)
assert baseline == sum(abs(b-a) for v in series.values() for a,b in zip(v[2:],v[3:]))/n

scores = []
for p,q in product(range(-6,7), repeat=2):
    assert worst10(p,q) == 10*max(abs(forecast(*errors,p,q)) for errors in product((-1,1), repeat=3))
    if worst10(p,q) <= 14:
        scores.append((mae(p,q),p,q))
best,p,q = min(scores)
assert (p,q) == min((i,j) for score,i,j in scores if score == best)
assert best == sum(abs((10+p)*a+(q-p)*b-q*c-10*y) for a,b,c,y in rows)/(10*n)
assert math.isfinite(best) and math.isfinite(baseline)
assert forecast(1,-1,1,2,-2) == Fraction(9,5) > Fraction(7,5)

print(json.dumps(dict(
    lemma='abs_mul',
    relevance='Specializing abs_mul to the ordered ring of real numbers gives |c e| = |c| |e|, so each error term has magnitude at most |c| when |e| is at most 1.',
    claim=False,
    counterexample=[2,-2,1,-1,1],
    p=p,q=q,worst_change=worst10(p,q)/10,
    proof='Ten times the forecast change is (10+p)e0 + (q-p)e1 - q e2. For all real errors in [-1,1], the triangle inequality bounds its absolute value by S = |10+p| + |q-p| + |q|. Choosing each error to match its coefficient sign attains S. Thus S <= 14 is necessary and sufficient. For p=2 and q=-2 the errors (1,-1,1) give a change of 1 + 0.4 + 0.4 = 1.8.',
    n=n,mae=float(best),baseline_mae=float(baseline),
    limitation='Selection and scoring used the same six traces, which can make the observed gain optimistic. Independent traces could favor persistence.'
),allow_nan=False))
