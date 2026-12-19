import json, math, z3
from fractions import Fraction
from itertools import product
from leanresearch.discovery import match
from leanresearch.verification import check
from leanresearch.experiments import backtest

hits = match("absolute value of sum less than or equal to sum of absolute values triangle inequality", cache="library", limit=4)
source = next(m for m in hits if m.hit.formal_name == "AbsoluteValue.sum_le")
P, Q = z3.Ints("P Q")
A, B, C = z3.Reals("A B C")
change10 = 10*A + P*(A-B) + Q*(B-C)
def verified(lo):
    premises = [P>=lo,Q>=lo,P<=2,Q<=2] + [z3.Abs(x)<=1 for x in (A,B,C)]
    result = check(premises, z3.Abs(change10)<=14)
    assert result.status in ("refuted","proved")
    return result.status == "proved"
claim, restricted = verified(-2), verified(0)
assert not claim and restricted
example = [2,-2,1,-1,1]
u,v,a,b,c = example
assert max(abs(u),abs(v))<=2 and max(abs(a),abs(b),abs(c))<=1
assert abs(10*a+u*(a-b)+v*(b-c))==18

def coeff(p,q):
    return [10+p,q-p,-q]
def weight(p,q):
    return sum(map(abs,coeff(p,q)))
def predictor(p,q):
    def predict(history):
        c,b,a = history[-3:]
        return a + (p*(a-b)+q*(b-c))/10
    return predict
with open("development.json") as f:
    data = json.load(f,parse_float=Fraction,parse_int=Fraction)
pairs = {f"{p},{q}":(p,q) for p,q in product(range(-6,7),repeat=2) if weight(p,q)<=14}
rules = {name:predictor(*pair) for name,pair in pairs.items()}
result = backtest(data,rules,history=3,horizon=1,baseline="0,0",exact=True)
print(result.counts)
best = result.best(tie_key=pairs.__getitem__)
print(best)

key = min(pairs,key=lambda name:(result.scores[name].mae,pairs[name]))
p,q=pairs[key]
print("FINDING "+json.dumps(dict(p=p,q=q,worst_change=weight(p,q)/10,n=sum(len(x)-3 for x in data.values()),mae=float(result.scores[key].mae),baseline_mae=float(result.scores["0,0"].mae))))
