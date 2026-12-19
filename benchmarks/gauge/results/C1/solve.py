import json, math, z3
from fractions import Fraction
from itertools import product
from leanresearch.discovery import match
from leanresearch.verification import check
from leanresearch.experiments import backtest
from leanresearch.journal import Journal

matches = match("absolute value sum", cache="library", limit=4)
lemma = next(m.hit.formal_name for m in matches if m.hit.formal_name == "Finset.abs_sum_le_sum_abs")
def bound10(p,q):
    return abs(10+p)+abs(q-p)+abs(q)
def forecast10(p,q,x0,x1,x2):
    return 10*x0+p*(x0-x1)+q*(x1-x2)
def predictor(p,q):
    return lambda w: forecast10(p,q,*reversed(w))/10

with open("development.json") as f:
    raw=f.read()
traces=json.loads(raw)
exact=json.loads(raw,parse_float=Fraction)
pairs=[(p,q) for p,q in product(range(-6,7),repeat=2) if bound10(p,q)<=14]
def label(p,q):
    return f"{p+6:02d},{q+6:02d}"
models={label(p,q):predictor(p,q) for p,q in pairs}
base=label(0,0)
exp=backtest(traces,models,history=3,horizon=1,baseline=base)
cases=[(v[i-1],v[i-2],v[i-3],v[i]) for v in exact.values() for i in range(3,len(v))]
n=len(cases)
assert n>0 and exp.counts=={k:len(v)-3 for k,v in traces.items()}
def loss(p,q):
    return sum(abs((10+p)*x+(q-p)*y-q*z-10*target) for x,y,z,target in cases)/(10*n)
scores={(p,q):loss(p,q) for p,q in pairs}
for pair,score in scores.items():
    mae=exp.scores[label(*pair)].mae
    assert math.isfinite(mae) and abs(float(score)-mae)<1e-10
mae,p,q=min((score,p,q) for (p,q),score in scores.items())

errors=z3.Reals("e0 e1 e2")
box=[z3.And(-1<=e,e<=1) for e in errors]
def within(p,q,b):
    d=forecast10(p,q,*errors)
    return z3.And(-b<=d,d<=b)
counter=[2,-2,1,-1,1]
assert abs(forecast10(*counter))==18>14
claim_test=check(box,z3.And(*[within(a,b,14) for a,b in product(range(-2,3),repeat=2)]))
assert claim_test.status=="refuted"
chosen_test=check(box,within(p,q,bound10(p,q)))
assert chosen_test.status=="proved"
journal=Journal("evidence.db")
journal.record("trial","discovery","Bound the absolute sum of three real forecast error terms",matches)
journal.record("trial","verification","All 25 small parameter pairs change by at most 1.4",claim_test)
journal.record("trial","verification",f"Selected pair {(p,q)} has change at most {bound10(p,q)}/10",chosen_test)
journal.record("trial","experiment","Pooled one-step MAE on development.json for every deployable pair. Labels encode p+6,q+6.",exp)
print(json.dumps(dict(lemma=lemma,
    relevance="Applying the finite-sum triangle inequality to three terms in the ordered additive group of reals bounds the absolute forecast change by the sum of their magnitudes.",
    claim=False,counterexample=counter,p=p,q=q,worst_change=bound10(p,q)/10,
    proof="Ten times the change is (10+p)e0+(q-p)e1-qe2. Since each real error has magnitude at most 1, its absolute value is bounded by |10+p|+|q-p|+|q|. Choosing each error as its coefficient's sign attains that sum. Thus sums at most 14 qualify, including equality. The counterexample gives 10+2(2)-2(-2)=18, a change of 1.8.",
    n=n,mae=float(mae),baseline_mae=float(scores[0,0]),
    limitation="Selection and scoring used the same six traces. Independent traces could reverse the ranking if their noise differs."),allow_nan=False))
