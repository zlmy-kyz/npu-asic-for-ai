# Trial on a copy only (ISSUES_npu_v0.md no. 148), not part of the flow yet; work files are in runs/diag3.
# trial on a copy: every cell that stands upside down is turned over in its place; which wires then still sit on the pins?
import odb,sys,collections,os,json
sys.path.insert(0,"/work/npu_v0/flow/eco"); from wires import *
db=odb.dbDatabase.create(); odb.read_db(db,os.environ["F"]); b=db.getChip().getBlock(); T=Tech(db.getTech(),b); R={}
for r in b.getRows(): R[r.getBBox().yMin()]=r.getOrient() in("R0","MY")
bad=[i for i in b.getInsts() if not i.getMaster().isBlock() and (i.getOrient() in("R0","MY"))!=R[i.getBBox().yMin()]]
F={"R0":"MX","MX":"R0","MY":"R180","R180":"MY"}; res=collections.Counter(); miss=[]; memo={}
def on(z,g,full):   # via metal against the pin's pieces
    return any(z[1]<q[3] and q[1]<z[3] and z[2]<q[4] and q[2]<z[4] for q in g) if not full else area([(max(z[1],q[1]),max(z[2],q[2]),min(z[3],q[3]),min(z[4],q[4])) for q in g if z[1]<q[3] and q[1]<z[3] and z[2]<q[4] and q[2]<z[4]])/((z[3]-z[1])*(z[4]-z[2]))
def look(i):
    o={}
    for t in i.getITerms():
        n=t.getNet()
        if not n or n.getSigType() not in("SIGNAL","CLOCK") or not n.getWire(): continue
        if n.getName() not in memo: memo[n.getName()]=[(e[2],e[3],z) for e in read(n.getWire(),False) if e[0]=="via" and e[1]=="Metal1" for z in T.shapes(e) if z[0]=="Metal1"]
        g=[(l.getName(),q.xMin(),q.yMin(),q.xMax(),q.yMax()) for l,q in t.getGeometries() if l.getName()=="Metal1"]
        o[t.getMTerm().getName()]=[(e[0],e[1],round(on(e[2],g,True),2)) for e in memo[n.getName()] if on(e[2],g,False)]
    return o
for i in bad:
    a=look(i); st=i.getPlacementStatus(); l=i.getLocation(); i.setPlacementStatus("PLACED"); i.setOrient(F[i.getOrient()]); i.setLocation(*l); i.setPlacementStatus(st); c=look(i)
    for p in a:
        k="same via" if a[p] and {x[0] for x in a[p]}<={x[0] for x in c[p]} else "via missed" if a[p] else "no via before"; res[i.getMaster().getName(),p,k]+=1
        if k!="same via": miss.append((i.getName(),i.getMaster().getName(),p,a[p],c[p]))
print(len(bad)); [print(k,v) for k,v in sorted(res.items())]; json.dump(miss,open("/work/npu_v0/flow/runs/diag3/miss.json","w")); [print(m) for m in miss[:5]]
odb.write_db(db,os.environ["OUT"])
