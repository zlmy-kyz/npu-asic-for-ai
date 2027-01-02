# Trial on a copy only (ISSUES_npu_v0.md no. 148), not part of the flow yet; work files are in runs/diag3.
# trial: every pin of the turned cells (and of place60088) gets a via that keeps its distance from all foreign Metal1 and Metal2
import odb,sys,collections,os,json
sys.path.insert(0,"/work/npu_v0/flow/eco"); from wires import *
db=odb.dbDatabase.create(); odb.read_db(db,os.environ["F"]); b=db.getChip().getBlock(); t=db.getTech(); T=Tech(t,b); S1,S2=180,210
L=[x[0] for x in list(json.load(open("/work/npu_v0/flow/runs/diag3/orient_b.json")).values())[0]["list"]]+["place60088"]; want=[]; grid=collections.defaultdict(list); R=2600
old={(n,p):a for n,m,p,a,c in json.load(open("/work/npu_v0/flow/runs/diag3/miss.json"))}
for c in L:
    i=b.findInst(c); q=i.getBBox()
    for it in i.getITerms():
        n=it.getNet()
        if not n or n.getSigType() not in("SIGNAL","CLOCK"): continue
        p=it.getMTerm().getName(); g=[(r.xMin(),r.yMin(),r.xMax(),r.yMax()) for l,r in it.getGeometries() if l.getName()=="Metal1"]; s=read(n.getWire())
        vs=[tuple(a[0]) for a in old[c,p]] if (c,p) in old else [e[2] for e in s if e[0]=="via" and e[1]=="Metal1" and any(z[1]<r[2] and r[0]<z[3] and z[2]<r[3] and r[1]<z[4] for z in T.shapes(e) if z[0]=="Metal1" for r in g)]
        for v in vs: want.append({"c":c,"m":i.getMaster().getName(),"p":p,"net":n.getName(),"v":tuple(v),"g":g,"n":len(vs),"o1":[],"o2":[],"o3":[],"s":None})
for k,w in enumerate(want):
    x,y=w["v"]
    for gx in range((x-R)//4000,(x+R)//4000+1):
        for gy in range((y-R)//4000,(y+R)//4000+1): grid[gx,gy].append(k)
def put(l,x1,y1,x2,y2,net,c=None,p=None):
    o={"Metal1":"o1","Metal2":"o2","Metal3":"o3"}[l]; seen=set()
    for gx in range(x1//4000,x2//4000+1):
        for gy in range(y1//4000,y2//4000+1):
            for k in grid.get((gx,gy),()):
                if k in seen: continue
                seen.add(k); w=want[k]; x,y=w["v"]
                if c!=w['c'] and net!=w["net"] and x1<x+R and x2>x-R and y1<y+R and y2>y-R: w[o].append((x1,y1,x2,y2))
GO={(w['net'],w['v']) for w in want}
for n in b.getNets():
    if n.getWire():
        for e in read(n.getWire(),False):
            if e[0]=='via' and e[1]=='Metal1' and (n.getName(),e[2]) in GO: continue
            for z in T.shapes(e):
                if z[0] in("Metal1","Metal2","Metal3"): put(z[0],*z[1:],n.getName())
    for w in n.getSWires():
        for x in w.getWires():
            if not x.isVia() and x.getTechLayer().getName() in("Metal1","Metal2","Metal3"): put(x.getTechLayer().getName(),x.xMin(),x.yMin(),x.xMax(),x.yMax(),n.getName())
            elif x.isVia():
                v=x.getTechVia() or x.getBlockVia(); p=x.getViaXY()
                for y in v.getBoxes():
                    if y.getTechLayer().getName() in("Metal1","Metal2","Metal3"): put(y.getTechLayer().getName(),y.xMin()+p[0],y.yMin()+p[1],y.xMax()+p[0],y.yMax()+p[1],n.getName())
near={q for q in grid}; LS=set(L)
def own(i,x0):   # Metal1 of the cell when its left edge is at x0: [(net or mark, box)]
    q=i.getBBox(); m=i.getMaster(); fx=i.getOrient() in('MY','R180'); fy=i.getOrient() in('MX','R180'); W0,H0=m.getWidth(),m.getHeight(); r=[]
    def tr(o): a,e,f,h=o.xMin(),o.yMin(),o.xMax(),o.yMax(); a,f=(W0-f,W0-a) if fx else (a,f); e,h=(H0-h,H0-e) if fy else (e,h); return (a+x0,e+q.yMin(),f+x0,h+q.yMin())
    r+=[("#obs",tr(o)) for o in m.getObstructions() if o.getTechLayer() and o.getTechLayer().getName()=="Metal1"]
    for it in i.getITerms(): r+=[(it.getNet().getName() if it.getNet() else "#none",tr(g)) for p in it.getMTerm().getMPins() for g in p.getGeometry() if g.getTechLayer().getName()=="Metal1"]
    return r
rowx=collections.defaultdict(list)
for i in b.getInsts(): q=i.getBBox(); rowx[q.yMin()].append((q.xMin(),q.xMax(),i.getName())) if not i.getMaster().isBlock() else None
for i in b.getInsts():
    if i.getMaster().isBlock():
        q=i.getBBox(); [rowx[y].append((q.xMin(),q.xMax(),i.getName())) for y in list(rowx) if q.yMin()-3360<y<q.yMax()]
for i in b.getInsts():
    if i.getName() in LS: continue
    q=i.getBBox()
    if i.getMaster().isBlock() or not any((x,y) in near for x in range(q.xMin()//4000,q.xMax()//4000+1) for y in range(q.yMin()//4000,q.yMax()//4000+1)): continue
    for o in i.getMaster().getObstructions():
        if o.getTechLayer() and o.getTechLayer().getName() in("Metal1","Metal2","Metal3"):
            a,e,f,h=o.xMin(),o.yMin(),o.xMax(),o.yMax(); fx=i.getOrient() in('MY','R180'); fy=i.getOrient() in('MX','R180'); W0,H0=i.getMaster().getWidth(),i.getMaster().getHeight(); a,f=(W0-f,W0-a) if fx else (a,f); e,h=(H0-h,H0-e) if fy else (e,h); put(o.getTechLayer().getName(),a+q.xMin(),e+q.yMin(),f+q.xMin(),h+q.yMin(),'#obs')
    for it in i.getITerms():
        nn=it.getNet().getName() if it.getNet() else "#none"
        for l,r in it.getGeometries():
            if l.getName() in("Metal1","Metal2","Metal3"): put(l.getName(),r.xMin(),r.yMin(),r.xMax(),r.yMax(),nn)
V={v:{l:tuple(x) for l,*x in T.via(v)[1]} for v in("Via1_XX_so","Via1_XY_so","Via1_YX_so","Via1_YY_so")}
def clear(r,o,s): return not any((max(0,q[0]-r[2],r[0]-q[2])**2+max(0,q[1]-r[3],r[1]-q[3])**2)<s*s for q in o)
def on(z,g): return area([(max(z[0],q[0]),max(z[1],q[1]),min(z[2],q[2]),min(z[3],q[3])) for q in g if z[0]<q[2] and q[0]<z[2] and z[1]<q[3] and q[1]<z[3]])/((z[2]-z[0])*(z[3]-z[1]))
ok=collections.Counter(); bad=[]; E=collections.defaultdict(list); big=[]
sh=sorted([(abs(dx)+abs(dy)+(300 if dx and dy else 0),dx,dy) for dx in range(-1260,1261,35) for dy in range(-1260,1261,35)])
def gap(r,q): return max(0,q[0]-r[2],r[0]-q[2])**2+max(0,q[1]-r[3],r[1]-q[3])**2
def notch(r,own,s):   # a gap in one's own metal that is narrower than the spacing and not filled by other own metal
    for q in own:
        if 0<gap(r,q)<s*s:
            xs=sorted((r[0],r[2],q[0],q[2]))[1:3]; ys=sorted((r[1],r[3],q[1],q[3]))[1:3]
            if xs[0]==xs[1] or ys[0]==ys[1] or on((xs[0],ys[0],xs[1],ys[1]),own+[r])<.999: return True
    return False
def solve(w,g,o1):
    x,y=w["v"]; best=None
    own2=[z[1:] for e in read(b.findNet(w["net"]).getWire(),False) if not(e[0]=="via" and e[1]=="Metal1" and e[2]==w["v"]) for z in T.shapes(e) if z[0]=="Metal2" and gap((x,y,x,y),z[1:])<2600**2]
    for c,dx,dy in sh:
        if best and c>=best[0]: break
        X,Y=x+dx,y+dy
        for v,bx in V.items():
            m1=tuple(a+d for a,d in zip(bx["Metal1"],(X,Y,X,Y))); m2=tuple(a+d for a,d in zip(bx["Metal2"],(X,Y,X,Y))); f=on(m1,g)
            if f<0.5 or not clear(m1,o1,S1) or (f<.999 and notch(m1,g,S1)): continue
            cc=c+(0 if f>.999 else 150*(1-f))
            if best and cc>=best[0]: continue
            for path in ([(x,y),(x,Y),(X,Y)],[(x,y),(X,y),(X,Y)]):
                q=[m2]+[(min(u[0],z[0])-100,min(u[1],z[1])-100,max(u[0],z[0])+100,max(u[1],z[1])+100) for u,z in zip(path,path[1:]) if u!=z]
                if all(clear(r,w["o2"],S2) for r in q) and not any(notch(r,own2+[z for z in q if z!=r],S2) for r in q): best=(cc,(X,Y),v,path); break
    return best
for c in L:
    i=b.findInst(c)
    for nn,z in own(i,i.getBBox().xMin()): put('Metal1',*z,nn,c)
cells=collections.defaultdict(list); moved={}
for w in want: cells[w["c"]].append(w)
for c,ws in cells.items():
    i=b.findInst(c); q=i.getBBox(); x0=q.xMin(); wd=q.xMax()-x0; row=[r for r in rowx[q.yMin()] if r[2]!=c]; lo=max([r[1] for r in row if r[1]<=x0]+[x0-2520]); hi=min([r[0] for r in row if r[0]>=x0+wd]+[x0+wd+2520]); got=None; tries=[k*420 for k in sorted(range(-6,7),key=abs) if lo<=x0+k*420 and x0+k*420+wd<=hi]
    for d in tries:
        sp=own(i,x0+d); r=[solve(w,[z for n,z in sp if n==w["net"]],w["o1"]+[z for n,z in sp if n!=w["net"]]) for w in ws]
        if all(r): got=(d,r); break
    ok[i.getMaster().getName(),"none" if not got else "in place" if got[0]==0 else "moved sideways"]+=1
    if not got: bad.append((c,i.getMaster().getName(),len(tries))); continue
    d,r=got
    if d: st=i.getPlacementStatus(); l=i.getLocation(); i.setPlacementStatus("PLACED"); i.setLocation(l[0]+d,l[1]); i.setPlacementStatus(st); moved[c]=d
    if d:
        for nn,z in own(i,x0+d): put('Metal1',*z,nn,c)
    for w,z in zip(ws,r):
        for l,bx in V[z[2]].items(): put(l,*(a+k for a,k in zip(bx,z[1]*2)),w["net"],c)
        for u,v in zip(z[3],z[3][1:]): u!=v and put("Metal2",min(u[0],v[0])-100,min(u[1],v[1])-100,max(u[0],v[0])+100,max(u[1],v[1])+100,w["net"],c)
    for w,z in zip(ws,r): E[w["net"]].append((w["v"],z)); z[0]>700 and big.append((c,w["p"],round(z[0])))
print("moved sideways",moved)
for k in sorted(ok.items()): print(*k)
print("no place",len(bad),bad[:12]); print("pins",len(want),"long",len(big),big[:5]); json.dump(bad,open("/work/npu_v0/flow/runs/diag3/noplace.json","w"))
for nn,l in E.items():
    w=b.findNet(nn).getWire(); s=read(w)
    for v0,(c,P,v,path,*up) in l:
        i=[i for i,e in enumerate(s) if e[0]=="via" and e[1]=="Metal1" and e[2]==v0]; assert len(i)==1,(nn,v0,len(i)); ru=s[i[0]][-1]; s[i[0]]=("via","Metal1",P,v,ru)
        for u,z in zip(path,path[1:]):
            if u!=z: s.append(("seg","Metal3" if up else "Metal2",u,z,None,None,ru))
        if up:
            s.append(("via","Metal2",P,up[0],ru)); s.append(("rect","Metal2",P,(-100,-up[1],100,720-up[1]),ru))
            if not up[2]: s.append(("via","Metal2",v0,"Via2_YX_so",ru))
    write(t,w,s)
odb.write_db(db,os.environ["OUT"])
