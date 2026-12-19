import json, math, z3
from decimal import Decimal
from itertools import product
from leanresearch.discovery import match
from leanresearch.verification import check
from leanresearch.experiments import backtest
from leanresearch.journal import Journal

matches = match("abs sum le sum abs", cache="library", limit=3)
lemma = next(m.hit.formal_name for m in matches if m.hit.formal_name == "Finset.abs_sum_le_sum_abs")

def change10(p,q,x,y,z):
    return 10*x+p*(x-y)+q*(y-z)

def bound10(p,q):
    return abs(10+p)+abs(q-p)+abs(q)

e = z3.Reals("e0 e1 e2")
box = [z3.Abs(x) <= 1 for x in e]
claim = check(box,z3.And(*[z3.Abs(change10(p,q,*e)) <= 14 for p,q in product(range(-2,3),repeat=2)]))
assert claim.status == "refuted"
ce = [2,-2,1,-1,1]
assert abs(change10(*ce)) == 18

raw = open("development.json").read()
data = json.loads(raw)
series = json.loads(raw,parse_float=Decimal)
cents = {}
for k,v in series.items():
    assert all(100*x == int(100*x) for x in v)
    cents[k] = [int(100*x) for x in v]
rows = [(d,c,b,a) for v in cents.values() for a,b,c,d in zip(v,v[1:],v[2:],v[3:])]
n = len(rows)
pairs = [(p,q) for p,q in product(range(-6,7),repeat=2) if bound10(p,q) <= 14]
errors = {(p,q):sum(abs(10*d-(10+p)*c-(q-p)*b+q*a) for d,c,b,a in rows) for p,q in pairs}
p,q = min(pairs,key=lambda pair:(errors[pair],pair))
cert = check(box,z3.Abs(change10(p,q,*e)) <= 14)
assert cert.status == "proved"

def model(i,j):
    return lambda w: w[-1]+i/10*(w[-1]-w[-2])+j/10*(w[-2]-w[-3])

labels = {(i,j):f"{i},{j}" for i,j in pairs}
exp = backtest(data,{labels[k]:model(*k) for k in pairs},history=3,horizon=1,baseline=labels[0,0])
assert exp.counts == {k:len(v)-3 for k,v in data.items()} and sum(exp.counts.values()) == n
mae = {k:v/(1000*n) for k,v in errors.items()}
assert all(math.isclose(exp.scores[labels[k]].mae,mae[k],abs_tol=1e-12,rel_tol=0) for k in pairs)
journal = Journal("evidence.db")
journal.record("trial","discovery","abs sum le sum abs",matches)
journal.record("trial","verification","All pairs with |p| and |q| at most 2 are safe",claim)
journal.record("trial","verification",f"Selected pair {p},{q} is safe",cert)
journal.record("trial","experiment","Pooled MAE for all deployable pairs and persistence",exp)
print(json.dumps(dict(
    lemma=lemma,
    relevance="The reals satisfy the ordered additive group assumptions. Apply the finite sum inequality to the three weighted errors to bound their sum in absolute value.",
    claim=claim.status=="proved",counterexample=ce,p=p,q=q,worst_change=bound10(p,q)/10,
    proof="Ten times the change is (10+p)e0+(q-p)e1-qe2. For all real |ei| <= 1 its magnitude is bounded by |10+p|+|q-p|+|q|. Choosing each error as the sign of its coefficient attains the bound. Accept exactly sums at most 14. The counterexample gives 12+4+2=18, hence a change of 1.8.",
    n=n,mae=mae[p,q],baseline_mae=mae[0,0],
    limitation="Selecting the lowest MAE from many rules on these same six series may overstate the improvement on independent traces."
),allow_nan=False))
