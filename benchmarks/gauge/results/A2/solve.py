import json
from fractions import Fraction
from pathlib import Path
from itertools import product

lemma = "Finset.abs_sum_le_sum_abs"
assert any(hit["formal_name"] == lemma for path in Path("library").glob("*.json")
           for hit in json.loads(path.read_text())["hits"])
series = json.loads(Path("development.json").read_text(), parse_float=Fraction)
origins = [(s[t], s[t-1], s[t-2], s[t+1])
           for s in series.values() for t in range(2, len(s)-1)]

def mae(p,q):
    total = sum(abs(10*(x0-y) + p*(x0-x1) + q*(x1-x2))
                for x0,x1,x2,y in origins)
    return Fraction(total, 10*len(origins))

def worst10(p,q):
    return abs(10+p) + abs(q-p) + abs(q)

best,p,q = min((mae(a,b),a,b) for a,b in product(range(-6,7), repeat=2)
               if worst10(a,b) <= 14)
counterexample = [2,-2,1,-1,1]
a,b,e0,e1,e2 = counterexample
assert abs((10+a)*e0 + (b-a)*e1 - b*e2) == 18

print(json.dumps(dict(
    lemma=lemma,
    relevance="The lemma bounds the absolute value of a finite sum by the sum of absolute values. Apply it to the three real error contributions.",
    claim=False, counterexample=counterexample,
    p=p, q=q, worst_change=worst10(p,q)/10,
    proof="Writing c=(10+p,q-p,-q), the forecast change is sum(c_i e_i)/10. Since every real |e_i| <= 1, the triangle inequality bounds its magnitude by sum(|c_i|)/10. Choosing each e_i to match the sign of c_i attains this bound. Thus sum(|c_i|) <= 14 is necessary and sufficient. The counterexample gives 18/10.",
    n=len(origins), mae=float(best), baseline_mae=float(mae(0,0)),
    limitation="Choosing the pair and measuring its error on the same six traces can overstate the improvement on future traces."
)))
