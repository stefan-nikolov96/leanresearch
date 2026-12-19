import json, pathlib
p,q,x,y,z=2,-2,1,-1,1
assert abs(10*x+p*(x-y)+q*(y-z))>14
print("FINDING "+json.dumps(dict(claim=False,counterexample=[p,q,x,y,z])))
data=json.load(open("development.json"))
print([(k,len(v),v[:3]) for k,v in data.items()])
paths=sorted(p for p in pathlib.Path("library").rglob("*") if p.is_file())
print(len(paths),[p.name for p in paths[:12]])
print(paths[0].read_text()[:750])
