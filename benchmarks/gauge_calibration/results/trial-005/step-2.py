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
print("FINDING "+json.dumps(result))
print(len(pairs),bt.counts,bt.scores[name].per_series,bt.best(tie_key=pairs.get))
for f in Path("library").glob("*.json"):
    d=json.loads(f.read_text())
    print(d["query"],[h["formal_name"] for h in d['hits']])
    for h in d["hits"]:
        if 'abs_sum' in h['formal_name'] or 'abs_add' in h['formal_name']:
            print(d['version'],h['rank'],h['formal_name'],h['type'])
