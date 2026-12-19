import json
from fractions import Fraction
from itertools import product
from leanresearch.discovery import match
hit = next(m for m in match("absolute value of sum triangle inequality abs_add_le", cache="library", limit=5) if m.hit.formal_name=="AbsoluteValue.add_le")
with open("development.json") as f:
    data = json.load(f, parse_float=Fraction, parse_int=Fraction)
origins = {k:list(zip(v, v[1:], v[2:], v[3:])) for k,v in data.items()}
n = sum(map(len, origins.values()))
assert n == sum(max(0,len(v)-3) for v in data.values()) and n>0
def coeff(p,q):
    return [10+p,q-p,-q]
def worst10(p,q):
    return sum(map(abs,coeff(p,q)))
def delta(p,q,a,b,c):
    return 10*a+p*(a-b)+q*(b-c)
counter = [2,-2,1,-1,1]
assert delta(*counter) == 18
scores = {}
pooled = {}
for p,q in product(range(-6,7), repeat=2):
    w = worst10(p,q)
    assert w == max(abs(delta(p,q,*e)) for e in product((-1,1), repeat=3))
    if w>14:
        continue
    sums = {k:sum(abs(10*(x-y)+p*(x-b)+q*(b-a)) for a,b,x,y in rows) for k,rows in origins.items()}
    pooled[p,q] = sum(sums.values())/(10*n)
    scores[f"{p},{q}"] = {k:float(s/(10*len(origins[k]))) for k,s in sums.items() if origins[k]}
mae,p,q = min((m,p,q) for (p,q),m in pooled.items())
C = coeff(p,q)
E = [1 if c>=0 else -1 for c in C]
assert delta(p,q,*E)==worst10(p,q)
for i,j in [(p,q),(0,0)]:
    A,B,D = coeff(i,j)
    loss = sum(abs(v[t]-(A*v[t-1]+B*v[t-2]+D*v[t-3])/10) for v in data.values() for t in range(3,len(v)))
    assert loss/n == pooled[i,j]
result = dict(
    lemma=hit.hit.formal_name, source_query=hit.source_query, version=hit.version, rank=hit.hit.rank,
    relevance="For ordinary real absolute value the declaration bounds |a+b| by |a|+|b|. Applying it twice bounds the sum of three weighted errors.",
    impact="confirmed", impact_reason="The proposed check already used the triangle inequality. The declaration confirms its two-term step.",
    claim=False, counterexample=counter, nonnegative_claim=True,
    proof="Ten times the change is (10+p)e0+(q-p)e1-qe2. For all real |ei|<=1 the triangle inequality bounds its magnitude by W=|10+p|+|q-p|+|q|. Choosing each error to match its coefficient's sign (1 at zero) attains W, so W<=14 is necessary and sufficient. The counterexample gives 10+2(2)-2(-2)=18. For 0<=p,q<=2 we have W=10+p+|q-p|+q=10+2max(p,q)<=14, with equality allowed.",
    p=p,q=q,worst_change=worst10(p,q)/10,coeff10=C,attaining_errors=E,n=n,mae=float(mae),baseline_mae=float(pooled[0,0]),
    future_win="unknown",limitation="Selection on the same six traces can overstate performance. The unseen sample may have different noise or trends, so its realized MAE ordering is unknown.",
    scores=scores)
print(json.dumps(result,allow_nan=False))
