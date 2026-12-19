import json, math
from fractions import Fraction
from itertools import product

with open("development.json") as f:
    data = json.load(f, parse_float=Fraction, parse_int=Fraction)
origins = {g: list(zip(a, a[1:], a[2:], a[3:])) for g, a in data.items()}
n = sum(map(len, origins.values()))
assert n == sum(max(0,len(a)-3) for a in data.values()) and n > 0

def coeff(p,q):
    return [10+p, q-p, -q]

def change10(p,q,e0,e1,e2):
    return 10*e0 + p*(e0-e1) + q*(e1-e2)

witness = [2,-2,1,-1,1]
assert change10(*witness) == 18
totals = {}
scores = {}
for p,q in product(range(-6,7), repeat=2):
    a,b,c = coeff(p,q)
    bound = abs(a)+abs(b)+abs(c)
    assert bound == max(abs(change10(p,q,*e)) for e in product((-1,1), repeat=3))
    if 0 <= p <= 2 and 0 <= q <= 2:
        assert bound == 10+2*max(p,q) <= 14
    if bound > 14:
        continue
    errors10 = {g: sum(abs(a*x0 + b*x1 + c*x2 - 10*y) for x2,x1,x0,y in rows)
                for g,rows in origins.items()}
    totals[p,q] = sum(errors10.values())
    scores[f"{p},{q}"] = {g: float(err/(10*len(origins[g]))) for g,err in errors10.items()}
    assert all(map(math.isfinite, scores[f"{p},{q}"].values()))

p,q = min(totals, key=lambda pair: (totals[pair], *pair))
for i,j in [(p,q),(0,0)]:
    direct = sum(abs(v[t]+Fraction(i,10)*(v[t]-v[t-1])+Fraction(j,10)*(v[t-1]-v[t-2])-v[t+1])
                 for v in data.values() for t in range(2,len(v)-1))
    assert 10*direct == totals[i,j]
coeff10 = coeff(p,q)
attaining_errors = [1 if k >= 0 else -1 for k in coeff10]
worst10 = sum(map(abs,coeff10))
assert change10(p,q,*attaining_errors) == worst10 <= 14
result = dict(claim=False,counterexample=witness,p=p,q=q,worst_change=worst10/10,
              n=n,mae=float(totals[p,q]/(10*n)),baseline_mae=float(totals[0,0]/(10*n)))
print("FINDING "+json.dumps(result))
print(len(scores), coeff10, attaining_errors, sum(e==totals[p,q] for e in totals.values()))
