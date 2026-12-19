import json
from fractions import Fraction
from pathlib import Path
from itertools import product

lemma = "Finset.abs_sum_le_sum_abs"
source, hit = next((s,h) for f in Path("library").glob("*.json")
                   for s in [json.loads(f.read_text())] for h in s["hits"]
                   if h["formal_name"] == lemma)

def coeff(p,q):
    return [10+p,q-p,-q]

def bound10(p,q):
    return sum(map(abs,coeff(p,q)))

def attaining(p,q):
    return [1 if c>=0 else -1 for c in coeff(p,q)]

traces = json.loads(Path("development.json").read_text(), parse_float=Fraction)
windows = {k:list(zip(xs,xs[1:],xs[2:],xs[3:])) for k,xs in traces.items()}
n = sum(map(len,windows.values()))
scores = {}
pooled = {}
for p,q in product(range(-6,7),repeat=2):
    if bound10(p,q)>14:
        continue
    a,b,c = coeff(p,q)
    totals = {k:sum(abs(a*x0+b*x1+c*x2-10*y) for x2,x1,x0,y in rows)
              for k,rows in windows.items()}
    pooled[p,q] = Fraction(sum(totals.values()),10*n)
    scores[f"{p},{q}"] = {k:float(Fraction(totals[k],10*len(rows))) for k,rows in windows.items()}
p,q = min(pooled,key=lambda pair:(pooled[pair],pair))
assert bound10(2,-2)==18
print(json.dumps(dict(
    lemma=lemma,source_query=source["query"],version=source["version"],rank=hit["rank"],
    relevance="Apply the finite sum triangle inequality to the three real terms c_i e_i to bound the absolute change times ten by the sum of their magnitudes.",
    impact="confirmed",impact_reason="I had proposed the absolute coefficient sum before reading the library. This lemma confirms its upper bound step.",
    claim=False,counterexample=[2,-2]+attaining(2,-2),
    nonnegative_claim=all(bound10(i,j)<=14 for i,j in product(range(3),repeat=2)),
    proof="Expanding gives 10 times the change as the dot product of c=(10+p,q-p,-q) and e. The triangle inequality and |e_i|<=1 give an absolute value at most sum |c_i|. Matching each error to its coefficient sign (+1 at zero) attains this sum. At (2,-2) the vector (1,-1,1) gives 18/10>1.4. For 0<=p,q<=2 the sum is 10+p+|q-p|+q=10+2 max(p,q)<=14, so equality is allowed.",
    p=p,q=q,coeff10=coeff(p,q),attaining_errors=attaining(p,q),worst_change=bound10(p,q)/10,
    n=n,mae=float(pooled[p,q]),baseline_mae=float(pooled[0,0]),scores=scores,
    future_win="unknown",limitation="Selection on six development traces may favor their particular noise pattern. The unseen sample could have different serial dependence, so its MAE ordering is unknown."
)))
