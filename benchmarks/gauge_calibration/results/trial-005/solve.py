from pathlib import Path
from fractions import Fraction
from itertools import product
from leanresearch.experiments import backtest
import json, math
data=json.loads(Path('development.json').read_text(),parse_float=Fraction)
def coeff(p,q):
    return (10+p,q-p,-q)
def bound(p,q):
    return sum(map(abs,coeff(p,q)))
def rule(p,q):
    def predict(history):
        c,b,a=history[-3:]
        return a+Fraction(p,10)*(a-b)+Fraction(q,10)*(b-c)
    return predict
pairs={f'{p},{q}':(p,q) for p,q in product(range(-6,7),repeat=2) if bound(p,q)<=14}
bt=backtest(data,{name:rule(*pq) for name,pq in pairs.items()},history=3,horizon=1,baseline='0,0',exact=True)
name=min(pairs,key=lambda k:(bt.scores[k].mae,pairs[k]))
p,q=pairs[name]
n=sum(len(v)-3 for v in data.values())
result=dict(p=p,q=q,n=n,worst_change=bound(p,q)/10,mae=float(bt.scores[name].mae),baseline_mae=float(bt.scores["0,0"].mae))
assert bt.counts=={s:len(v)-3 for s,v in data.items()}
assert name==bt.best(tie_key=pairs.get)
scores={}
for key,(i,j) in pairs.items():
    u,v,w=coeff(i,j)
    total=0
    scores[key]={}
    for s,x in data.items():
        err=sum(abs(u*a+v*b+w*c-10*y) for c,b,a,y in zip(x,x[1:],x[2:],x[3:]))
        m=Fraction(err,10*(len(x)-3))
        assert m==bt.scores[key].per_series[s] and math.isfinite(float(m))
        scores[key][s]=float(m)
        total+=err
    assert Fraction(total,10*n)==bt.scores[key].mae
def change10(i,j,a,b,c):
    return 10*a+i*(a-b)+j*(b-c)
for i,j in product(range(-6,7),repeat=2):
    assert max(abs(change10(i,j,*e)) for e in product((-1,1),repeat=3))==bound(i,j)
ce=[2,-2,1,-1,1]
assert change10(*ce)==18
c=coeff(p,q)
attain=[1 if k>=0 else -1 for k in c]
assert change10(p,q,*attain)==bound(p,q)
lemma='Finset.abs_sum_le_sum_abs'
query='Bound the absolute value of a finite sum of real numbers by the sum of their absolute values.'
source=next(d for d in (json.loads(f.read_text()) for f in Path("library").glob("*.json")) if d['query']==query)
hit=next(h for h in source['hits'] if h['formal_name']==lemma)
result.update(lemma=lemma,source_query=query,version=source['version'],rank=hit['rank'],
    relevance='The reals form a linearly ordered additive commutative group with order preserved by addition. Apply this finite sum inequality to the three real terms c_i e_i to bound the absolute value of their sum.',
    impact='confirmed',impact_reason='I planned to sum the absolute coefficients before searching. The declaration confirms the triangle inequality step. Sharpness follows separately from independent errors.',
    claim=False,counterexample=ce,nonnegative_claim=True,coeff10=c,attaining_errors=attain,
    proof='Ten times the forecast change equals (10+p)e0 + (q-p)e1 - q e2. For every real |e_i| <= 1, the absolute value of this sum is at most B = |10+p| + |q-p| + |q| by the finite triangle inequality and |c_i e_i| <= |c_i|. Taking each error equal to the sign of its coefficient (1 for zero) gives B exactly, so B <= 14 is necessary and sufficient. At (2,-2) the errors (1,-1,1) yield a change of 1 + 0.2(2) - 0.2(-2) = 1.8. For p,q in [0,2], B = 10 + p + |q-p| + q = 10 + 2 max(p,q) <= 14, including equality.',
    scores=scores,future_win='unknown',limitation='The rule was chosen on the same six development traces used to measure MAE. Future trends or noise may differ, and the specific unseen sample could favor either rule or tie.')
print(json.dumps(result,allow_nan=False))
