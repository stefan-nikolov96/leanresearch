import json,z3
from leanresearch.verification import check
from leanresearch.discovery import match
p,q=z3.Ints("p q")
a,b,c=z3.Reals("a b c")
bound=z3.Abs(10*a+p*(a-b)+q*(b-c))<=14
for lo in [-2,0]:
    test=check([p>=lo,q>=lo,p<=2,q<=2]+[z3.Abs(x)<=1 for x in (a,b,c)],bound)
    print(test.status,test.witness)
assert abs(10+2*(1-(-1))-2*(-1-1))==18
print('FINDING '+json.dumps(dict(claim=False,counterexample=[2,-2,1,-1,1])))
for m in match("absolute value of sum less than or equal to sum of absolute values triangle inequality",cache="library",limit=4):
    print(m.source_query,m.version,m.hit)
d=json.load(open("development.json"))
print([(s,len(x),x[:3]) for s,x in d.items()])
