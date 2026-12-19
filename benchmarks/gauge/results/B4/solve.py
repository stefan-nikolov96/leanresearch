import json
from fractions import Fraction
from itertools import product

with open("development.json") as source:
    traces = json.load(source, parse_float=Fraction)
obs = [(a,b,c,y) for x in traces.values()
       for c,b,a,y in zip(x,x[1:],x[2:],x[3:])]
n = len(obs)
assert n == sum(max(0,len(x)-3) for x in traces.values()) and n > 0

def worst10(p,q):
    return abs(10+p)+abs(q-p)+abs(q)

def mae(p,q):
    total = sum(abs((10+p)*a+(q-p)*b-q*c-10*y) for a,b,c,y in obs)
    return Fraction(total,10*n)

scores = [(mae(p,q),p,q) for p,q in product(range(-6,7),repeat=2)
          if worst10(p,q) <= 14]
best,p,q = min(scores)
baseline = mae(0,0)
assert baseline == sum(abs(y-a) for a,b,c,y in obs)/n
assert best == sum(abs(a+Fraction(p,10)*(a-b)+Fraction(q,10)*(b-c)-y)
                   for a,b,c,y in obs)/n

counterexample = [2,-2,1,-1,1]
u,v,e0,e1,e2 = counterexample
assert max(abs(u),abs(v)) <= 2 and max(abs(e0),abs(e1),abs(e2)) <= 1
assert abs(10*e0+u*(e0-e1)+v*(e1-e2)) == 18 > 14
print(json.dumps(dict(
    lemma="Finset.abs_sum_le_sum_abs",
    relevance="Applied to three real terms, the finite sum triangle inequality bounds the absolute forecast change by the sum of the three absolute contributions.",
    claim=False, counterexample=counterexample,
    p=p,q=q,worst_change=worst10(p,q)/10,
    proof="Let c=(10+p,q-p,-q). The change is sum(c_i e_i)/10. For every real |e_i| <= 1 its magnitude is bounded by sum(|c_i|)/10. Independent errors e_i=sign(c_i) attain this bound, so a sum at most 14 is necessary and sufficient. The chosen rule has c=(12,0,-2) and attains 1.4. The colleague's pair (2,-2) gives 1+0.2(1-(-1))-0.2(-1-1)=1.8 on the indicated errors.",
    n=n,mae=float(best),baseline_mae=float(baseline),
    limitation="Selecting and scoring on the same six traces may overstate the improvement over persistence. Independent traces could reverse the ranking."
), allow_nan=False))
