import json, math, itertools, z3
from fractions import Fraction
from leanresearch.discovery import match
from leanresearch.verification import check
from leanresearch.experiments import backtest
from leanresearch.journal import Journal

matches = match("abs_add_le absolute value triangle inequality abs_mul", cache="library", limit=6)
lemma = next(m.hit.formal_name for m in matches if m.hit.formal_name=="AbsoluteValue.add_le")

def sharp10(p,q):
    return abs(10+p)+abs(q-p)+abs(q)
def change10(p,q,a,b,c):
    return 10*a+p*(a-b)+q*(b-c)

pairs = [(p,q) for p,q in itertools.product(range(-6,7), repeat=2) if sharp10(p,q)<=14]
counter = [2,-2,1,-1,1]
assert max(map(abs,counter[:2]))<=2 and max(map(abs,counter[2:]))<=1 and abs(change10(*counter))>14
e = z3.Reals("e0 e1 e2")
box = [z3.Abs(x)<=1 for x in e]
def verify(p,q):
    return check(box,z3.Abs(change10(p,q,*e))<=14)
claim_test=verify(*counter[:2])
assert claim_test.status=="refuted"

with open("development.json") as f:
    data=json.load(f)
def model(p,q):
    return lambda w: w[2]+p/10*(w[2]-w[1])+q/10*(w[1]-w[0])
models = {str(pair):model(*pair) for pair in pairs}
result=backtest(data, models, history=3,horizon=1, baseline=str((0,0)))
assert result.counts=={k:len(v)-3 for k,v in data.items()}
n=sum(result.counts.values())
windows=[]
for values in data.values():
    v=[Fraction(str(x)) for x in values]
    windows.extend(zip(v,v[1:],v[2:],v[3:]))
assert n==len(windows)
def score(p,q):
    return sum(abs((10+p)*c+(q-p)*b-q*a-10*d) for a,b,c,d in windows)/(10*n)
scores={pair:score(*pair) for pair in pairs}
for pair,val in scores.items():
    m=result.scores[str(pair)].mae
    assert math.isfinite(m) and abs(m-float(val))<1e-10
mae,p,q=min((v,*pair) for pair,v in scores.items())
proof_test=verify(p,q)
assert proof_test.status=="proved"

journal=Journal("evidence.db")
journal.record("trial","discovery","Triangle inequality for the error terms",matches)
journal.record("trial","verification","For p=2 and q=-2 is the change at most 1.4?",claim_test)
journal.record("trial","verification",f"For p={p} and q={q} is the change at most 1.4?",proof_test)
journal.record("trial","experiment","Pooled one-step MAE of all deployable rules and persistence",result)

print(json.dumps(dict(
    lemma=lemma,
    relevance="Applied twice with ordinary real absolute value, this bounds the magnitude of the three error terms added together by the sum of their magnitudes.",
    claim=False,counterexample=counter,p=p,q=q,worst_change=sharp10(p,q)/10,
    proof="Ten times the forecast change equals (10+p)e0 + (q-p)e1 - q e2. For all real |ei| <= 1, the triangle inequality bounds its magnitude by |10+p| + |q-p| + |q|. Choosing each error to be the sign of its coefficient attains the bound. I kept exactly the pairs with sum <= 14. For (2,-2), errors (1,-1,1) give a change of 1.8.",
    n=n,mae=float(mae),baseline_mae=float(scores[(0,0)]),
    limitation="Selecting the lowest MAE on these same six traces can overstate the improvement on independent traces."
),allow_nan=False))
