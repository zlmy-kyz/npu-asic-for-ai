import collections,sys
def guides(f):
    d=collections.defaultdict(list); n=None
    for l in open(f):
        p=l.split()
        if len(p)==5: d[n].append((*map(int,p[:4]),p[4]))
        elif p and p[0] not in "()": n=p[0].replace("\\","")
    return d
bb={}
for l in open('runs/trial_c/sta/bb.txt'):
    p=l.split(); bb[p[0].replace("\\","")]=(p[1],*map(int,p[2:]))
for f in sys.argv[1:]:
    G=guides(f); big=[];tot=0
    for n,r in G.items():
        L=0
        cells=set()
        for x0,y0,x1,y1,_ in r:
            L+=max(x1-x0,y1-y0)-6300
        tot+=L
        if n not in bb: continue
        t,x0,y0,x1,y1=bb[n]; h=(x1-x0)+(y1-y0)
        if L>2*h+600000: big.append((L/1000,h/1000,t,n,(x0//1000,y0//1000,x1//1000,y1//1000)))
    big.sort(reverse=True); print(f,'total %.2f m'%(tot/1e9),'nets with route > 2x half perimeter + 600 um:',len(big),'sum %.0f mm'%(sum(b[0] for b in big)/1000),'clock',sum(b[2]=='CLOCK' for b in big))
    for b in big[:8]: print('  ',b)
    print('   where', collections.Counter((b[4][0]//300*300,b[4][1]//300*300) for b in big).most_common(6))
