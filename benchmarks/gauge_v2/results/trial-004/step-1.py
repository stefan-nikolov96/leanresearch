from leanresearch.verification import check
import z3, json
from pathlib import Path
w=[2,-2,1,-1,1]
p,q,a,b,c=w
assert 10*a+p*(a-b)+q*(b-c)==18
print('FINDING',json.dumps({'claim':False,'counterexample':w}))
p,q=z3.Ints('p q')
a,b,c=z3.Reals('a b c')
d=10*a+p*(a-b)+q*(b-c)
for low in [-2,0]:
    test=check([z3.And(low<=v,v<=2) for v in (p,q)]+[z3.And(-1<=v,v<=1) for v in (a,b,c)], z3.Abs(d)<=14)
    print(low,test.status, test.witness)
D=json.loads(Path('development.json').read_text())
print([(k,len(v),v[:3]) for k,v in D.items()][:6])
files=[f for f in Path("library").rglob("*") if f.is_file()]
print(len(files),[str(f) for f in files][:20])
print(files[0].read_text()[:1000])
