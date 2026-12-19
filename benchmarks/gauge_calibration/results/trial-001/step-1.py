import json,pathlib
p,q=2,-2
a=(10+p,q-p,-q)
errors=[1 if c>=0 else -1 for c in a]
assert sum(x*y for x,y in zip(a,errors))>14
print("FINDING",json.dumps(dict(claim=False,counterexample=[p,q]+errors)))
print([(k,len(v),v[:4]) for k,v in json.load(open("development.json")).items()])
files=[f for f in pathlib.Path("library").rglob("*") if f.is_file()]
print(len(files), [str(f) for f in files[:8]])
print(files[0].read_text()[:620])
