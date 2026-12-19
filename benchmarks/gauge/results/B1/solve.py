import json
from itertools import product
from fractions import Fraction

with open("development.json") as source:
    data = json.load(source, parse_float=Fraction, parse_int=Fraction)
rows = [(x,y,z,target) for s in data.values()
        for z,y,x,target in zip(s,s[1:],s[2:],s[3:])]
n = len(rows)
assert n == sum(max(0,len(s)-3) for s in data.values()) == 246

def change10(p,q,e0,e1,e2):
    return 10*e0 + p*(e0-e1) + q*(e1-e2)

def bound10(p,q):
    return abs(10+p)+abs(q-p)+abs(q)

def mae(p,q):
    return sum(abs(change10(p,q,x,y,z)-10*t) for x,y,z,t in rows)/(10*n)

candidates=[]
for p,q in product(range(-6,7),repeat=2):
    assert bound10(p,q)==max(abs(change10(p,q,*e)) for e in product((-1,1),repeat=3))
    if bound10(p,q)<=14:
        candidates.append((mae(p,q),p,q))
best,p,q = min(candidates)
baseline=mae(0,0)
assert baseline==sum(abs(s[i]-s[i-1]) for s in data.values() for i in range(3,len(s)))/n
assert best==sum(abs((10+p)*x+(q-p)*y-q*z-10*t) for x,y,z,t in rows)/(10*n)
witness=[2,-2,1,-1,1]
assert change10(*witness)==18>14
print(json.dumps(dict(
    lemma="Finset.abs_sum_le_sum_abs",
    relevance="The reals form a linearly ordered additive commutative group. Applying this finite triangle inequality to the three weighted errors bounds their absolute sum by the sum of their absolute values.",
    claim=False, counterexample=witness,
    p=p,q=q,worst_change=bound10(p,q)/10,
    proof="For c=(10+p,q-p,-q), ten times the forecast change is the dot product c·e. For every real |e_i| <= 1, |c·e| <= sum |c_i||e_i| <= sum |c_i|. Choosing each e_i to match its coefficient's sign attains equality. Thus the exact test is sum |c_i| <= 14. The selected pair gives (12,0,-2), attaining 1.4. With p=2 and q=-2 the listed errors give 1 + 0.2(2) - 0.2(-2) = 1.8.",
    n=n,mae=float(best),baseline_mae=float(baseline),
    limitation="Selection and scoring used the same six traces, so the improvement over persistence could be smaller on independent traces."
),allow_nan=False))
