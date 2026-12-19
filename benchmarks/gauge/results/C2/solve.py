import json, math, z3
from fractions import Fraction
from itertools import product
from leanresearch.discovery import match
from leanresearch.verification import check
from leanresearch.experiments import backtest
from leanresearch.journal import Journal

journal = Journal("evidence.db")
hits = match("triangle inequality absolute value", cache="library", limit=3)
lemma = next(m.hit.formal_name for m in hits if m.hit.formal_name=="AbsoluteValue.add_le")
journal.record("trial", "discovery", "triangle inequality absolute value", hits)

def change10(p,q,a,b,c):
    return 10*a+p*(a-b)+q*(b-c)
def bound10(p,q):
    return abs(10+p)+abs(q-p)+abs(q)
e = z3.Reals("e0 e1 e2")
box = [z3.Abs(x)<=1 for x in e]
claim_test = check(box,z3.Abs(change10(2,-2,*e))<=14)
assert claim_test.status=="refuted"
ce = [2,-2,1,-1,1]
assert change10(*ce)==18
journal.record("trial", "verification", "Colleague guarantee at p=2, q=-2", claim_test)

with open("development.json") as f:
    data = json.load(f)
assert all(math.isfinite(x) for seq in data.values() for x in seq)
pairs = [(p,q) for p,q in product(range(-6,7),repeat=2) if bound10(p,q)<=14]
def forecast(p,q):
    return lambda w: change10(p,q,w[-1],w[-2],w[-3])/10
bt = backtest(data,{str(k): forecast(*k) for k in pairs},history=3,horizon=1,baseline=str((0,0)))
journal.record("trial", "experiment", "Pooled MAE for all deployable pairs against persistence", bt)
assert bt.counts=={k:max(0,len(v)-3) for k,v in data.items()}
n = sum(bt.counts.values())

with open("development.json") as f:
    exact = json.load(f,parse_float=Fraction)
rows = [(s[i-1],s[i-2],s[i-3],s[i]) for s in exact.values() for i in range(3,len(s))]
assert len(rows)==n
def loss(p,q):
    return sum(abs((10+p)*a+(q-p)*b-q*c-10*y) for a,b,c,y in rows)/Fraction(10*n)
scores = {k:loss(*k) for k in pairs}
for k,value in scores.items():
    assert math.isclose(bt.scores[str(k)].mae,float(value),rel_tol=1e-12,abs_tol=1e-12)
mae,p,q = min((v,*k) for k,v in scores.items())
limit = bound10(p,q)
selected = check(box,z3.Abs(change10(p,q,*e))<=limit)
assert selected.status=="proved"
journal.record("trial","verification",f"Sharp upper bound at p={p}, q={q}",selected)
print(json.dumps(dict(
    lemma=lemma,
    relevance="Apply the declaration twice with the ordinary real absolute value to bound a sum of three weighted errors by the sum of their magnitudes.",
    claim=False,counterexample=ce,p=p,q=q,worst_change=limit/10,
    proof="Ten times the forecast change is (10+p)e0 + (q-p)e1 - q e2. For all real errors of magnitude at most one, the triangle inequality bounds its magnitude by |10+p| + |q-p| + |q|. Choosing each error to match its coefficient's sign attains this sum. The cutoff is therefore 14 inclusive. At (2,-2) the given errors yield 1.8, while (2,2) attains 1.4.",
    n=n,mae=float(mae),baseline_mae=float(scores[0,0]),
    limitation="Selecting the lowest MAE on these same six traces can overstate the improvement on independent traces."
),allow_nan=False))
