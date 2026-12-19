from pathlib import Path
import json
p,q,e0,e1,e2=2,-2,1,-1,1
assert abs(10*e0+p*(e0-e1)+q*(e1-e2))>14
print("FINDING "+json.dumps(dict(claim=False,counterexample=[p,q,e0,e1,e2])))
files=list(Path('library').rglob('*'))
print(len(files), [str(f) for f in files[:20]])
print(next(f for f in files if f.is_file()).read_text()[:750])
print([(k,len(v),v[:3]) for k,v in json.loads(Path('development.json').read_text()).items()])
