import json
from leanresearch.discovery import match
p,q=2,-2
a,b,c=1,-1,1
assert 10*a+p*(a-b)+q*(b-c)>14
print("FINDING",json.dumps(dict(claim=False,counterexample=[p,q,a,b,c])))
d=json.load(open("development.json"))
print([(k,len(v),v[:3]) for k,v in d.items()])
for m in match("absolute value of sum triangle inequality abs_add_le", cache="library", limit=5):
 print(m.source_query, m.version,m.hit)
