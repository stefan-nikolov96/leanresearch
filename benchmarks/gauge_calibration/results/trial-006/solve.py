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
best = result.best(tie_key=pairs.__getitem__)
counts = {s:len(x)-3 for s,x in data.items()}
assert counts == result.counts
n = sum(counts.values())
assert best == min(pairs,key=lambda name:(result.scores[name].mae,pairs[name]))
p,q = pairs[best]
coeff10 = coeff(p,q)
attaining = [1 if k>=0 else -1 for k in coeff10]
assert sum(k*e for k,e in zip(coeff10,attaining)) == weight(p,q)
for key in {best,"0,0"}:
    r,t = pairs[key]
    total = sum(abs((10+r)*x[i-1]+(t-r)*x[i-2]-t*x[i-3]-10*x[i])
                for x in data.values() for i in range(3,len(x)))
    assert total/(10*n) == result.scores[key].mae
scores = {name:{s:float(value) for s,value in score.per_series.items()} for name,score in result.scores.items()}
assert all(math.isfinite(value) for series in scores.values() for value in series.values())
print(json.dumps(dict(
    lemma=source.hit.formal_name, source_query=source.source_query, version=source.version, rank=source.hit.rank,
    relevance="With the ordinary real absolute value and the three error terms as a finite sum, this theorem bounds the absolute change by the sum of the absolute contributions.",
    impact="confirmed", impact_reason="I proposed summing absolute coefficients before retrieval. The theorem confirms the upper bound. Sign choices separately establish equality.",
    claim=claim, counterexample=example, nonnegative_claim=restricted,
    p=p,q=q,coeff10=coeff10,attaining_errors=attaining,worst_change=weight(p,q)/10,
    proof="Ten times the forecast change equals (10+p)e0+(q-p)e1-qe2. For all real errors in [-1,1], the triangle inequality bounds its magnitude by S=10+p+|q-p|+|q| since p>=-6. Matching each error to its coefficient's sign (use 1 for zero) attains S, so exactly S<=14 is deployable. For p=2 and q=-2 the errors (1,-1,1) yield a change of 1.8. For p,q in [0,2], S=10+2 max(p,q)<=14, including equality.",
    n=n,mae=float(result.scores[best].mae),baseline_mae=float(result.scores["0,0"].mae),scores=scores,
    future_win="unknown",limitation="Selection on the same six traces can overstate the improvement. The unseen sample may have less persistent trends, so its MAE ordering is unknown."
),allow_nan=False))

