import json, math, z3
from fractions import Fraction
from itertools import product
from leanresearch.discovery import match
from leanresearch.verification import check
from leanresearch.experiments import backtest
from leanresearch.journal import Journal

matches = match("abs_add_le triangle inequality absolute value",cache="library", limit=6)
lemma=next(m.hit.formal_name for m in matches if m.hit.formal_name=="AbsoluteValue.add_le")
raw = open("development.json").read()
data=json.loads(raw)
series=json.loads(raw,parse_float=Fraction)
origins = [(c,b,a,d) for v in series.values() for a,b,c,d in zip(v,v[1:],v[2:],v[3:])]
n=len(origins)
def bound(p,q):
    return abs(10+p)+abs(q-p)+abs(q)
allowed=[(a,b) for a,b in product(range(-6,7), repeat=2) if bound(a,b)<=14]
def forecast(a,b):
    def f(w):
        x2,x1,x0=w
        return x0+a/10*(x0-x1)+b/10*(x1-x2)
    return f
models={str(k):forecast(*k) for k in allowed}
exp=backtest(data,models,history=3,horizon=1,baseline=str((0,0)))
assert exp.counts=={k:len(v)-3 for k,v in series.items()} and sum(exp.counts.values())==n
scores={(a,b):sum(abs((10+a)*x+(b-a)*y-b*z-10*t) for x,y,z,t in origins)/(10*n) for a,b in allowed}
for k,value in scores.items():
    observed=exp.scores[str(k)].mae
    assert math.isfinite(observed) and abs(observed-float(value))<1e-10
mae,p,q=min((v,*k) for k,v in scores.items())
worst=bound(p,q)/10
e0,e1,e2=z3.Reals("e0 e1 e2")
box=[z3.Abs(x)<=1 for x in (e0,e1,e2)]
def delta10(a,b,x,y,z):
    return 10*x+a*(x-y)+b*(y-z)
counter=[2,-2,1,-1,1]
assert max(map(abs,counter[:2]))<=2 and max(map(abs,counter[2:]))<=1 and abs(delta10(*counter))==18
claim=check(box,z3.Abs(delta10(2,-2,e0,e1,e2))<=14)
safe=check(box,z3.Abs(delta10(p,q,e0,e1,e2))<=bound(p,q))
assert claim.status=="refuted" and safe.status=="proved"

journal=Journal("evidence.db")
journal.record("trial","discovery","Triangle inequality for real absolute value",matches)
journal.record("trial","verification","All errors for p=2, q=-2 give change at most 1.4",claim)
journal.record("trial","verification",f"Uniform upper bound {worst} for p={p}, q={q}",safe)
journal.record("trial","experiment","Pooled one-step MAE for all feasible pairs versus persistence",exp)
print(json.dumps(dict(
    lemma=lemma,
    relevance="Apply the inequality twice with ordinary real absolute value to bound the magnitude of the sum of three weighted errors by the sum of their magnitudes.",
    claim=False,counterexample=counter,p=p,q=q,worst_change=worst,
    proof="Ten times the change is (10+p)e0+(q-p)e1-qe2. For all real |ei| <= 1 the triangle inequality bounds its magnitude by |10+p|+|q-p|+|q|. Choosing each error to match its coefficient's sign attains this sum. Thus keep exactly sums <= 14, including 14 for (2,2). At (2,-2) the errors (1,-1,1) give change 1.8.",
    n=n,mae=float(mae),baseline_mae=float(scores[0,0]),
    limitation="Choosing the minimum on the same six traces used to report MAE may overstate the improvement. Independent traces could reverse the ranking."
),allow_nan=False))
