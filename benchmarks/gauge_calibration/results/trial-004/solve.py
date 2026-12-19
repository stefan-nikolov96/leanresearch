import json
from fractions import Fraction
from itertools import product
from pathlib import Path
import z3
from leanresearch.verification import check

lemma='Finset.abs_sum_le_sum_abs'
source,hit=next((s,h) for f in Path('library').glob('*.json')
                for s in [json.loads(f.read_text())] for h in s['hits'] if h['formal_name']==lemma)
P,Q=z3.Ints('P Q')
A,B,C=z3.Reals('A B C')
delta=10*A+P*(A-B)+Q*(B-C)
def verify(lower):
    bounds=[z3.And(lower<=v,v<=2) for v in (P,Q)]+[z3.And(-1<=v,v<=1) for v in (A,B,C)]
    return check(bounds,z3.Abs(delta)<=14).status
assert verify(-2)=='refuted' and verify(0)=='proved'
witness=[2,-2,1,-1,1]
p,q,a,b,c=witness
assert 10*a+p*(a-b)+q*(b-c)==18

data=json.loads(Path('development.json').read_text(),parse_float=Fraction,parse_int=Fraction)
origins={k:list(zip(v[2:],v[1:],v,v[3:])) for k,v in data.items()}
n=sum(map(len,origins.values()))
assert n==sum(max(0,len(v)-3) for v in data.values()) and n>0
scores={}
totals={}
def coefficients(p,q):
    return [10+p,q-p,-q]
for p,q in product(range(-6,7),repeat=2):
    weights=coefficients(p,q)
    bound=sum(map(abs,weights))
    assert bound==max(abs(10*a+p*(a-b)+q*(b-c)) for a,b,c in product((-1,1),repeat=3))
    if bound>14:
        continue
    errors={k:sum(abs(10*(x-y)+p*(x-u)+q*(u-v)) for x,u,v,y in rows)
            for k,rows in origins.items()}
    totals[p,q]=sum(errors.values())
    scores[f'{p},{q}']={k:float(e/(10*len(origins[k]))) for k,e in errors.items() if origins[k]}
p,q=min(totals,key=lambda pair:(totals[pair],*pair))
coeff=coefficients(p,q)
attaining=[1 if c>=0 else -1 for c in coeff]
assert sum(c*e for c,e in zip(coeff,attaining))==sum(map(abs,coeff))
for pair in [(0,0),(p,q)]:
    r,s,t=coefficients(*pair)
    assert totals[pair]==sum(abs(r*v[i-1]+s*v[i-2]+t*v[i-3]-10*v[i])
                              for v in data.values() for i in range(3,len(v)))
print(json.dumps(dict(
    lemma=lemma,source_query=source['query'],version=source['version'],rank=hit['rank'],
    relevance='The reals satisfy the ordered additive commutative group hypotheses. Apply the lemma to the three products of coefficients and errors to bound the absolute sum by the sum of absolute products.',
    impact='confirmed',impact_reason='I had proposed the absolute coefficient sum before lookup. This declaration confirms the upper bound step.',
    claim=False,counterexample=witness,nonnegative_claim=True,
    p=p,q=q,coeff10=coeff,attaining_errors=attaining,worst_change=sum(map(abs,coeff))/10,
    proof='Ten times the change is (10+p)e0+(q-p)e1-qe2. For all real errors of magnitude at most one, the triangle inequality bounds its magnitude by S=10+p+|q-p|+|q| since p>=-6. Independent errors equal to each coefficient sign (take +1 at zero) attain S. Thus S<=14 is necessary and sufficient. At (2,-2), errors (1,-1,1) give 10+2(2)-2(-2)=18, violating the bound. On 0<=p,q<=2, S=10+2 max(p,q)<=14, including equality.',
    n=n,mae=float(totals[p,q]/(10*n)),baseline_mae=float(totals[0,0]/(10*n)),
    scores=scores,future_win='unknown',
    limitation='The same six traces were used for selection and scoring. Different noise or serial dependence on the unseen sample could reverse the MAE ranking, so the specific future winner is unknown.'
),allow_nan=False))
