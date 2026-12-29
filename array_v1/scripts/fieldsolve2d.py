#!/usr/bin/env python3
"""Which of the PDK's two typical OpenRCX rule files is right? 2-D field solver
(finite differences) for a minimum-width wire with a neighbour on both sides,
on the SG13G2 stack of the PDK's own sg13g2_typ.itf, against the coefficients in
the rule files. All capacitances in fF/um; total = 2 x (coupling + fringe).
usage (container): fieldsolve2d.py"""
import numpy as np, scipy.sparse as sp, scipy.sparse.linalg as sl, sys
Z={"GP":(0.4,0.56)}; z=0.4+0.05+0.59      # field oxide, nitride, dummyOx
# ITF: Trench/Activ are below the field oxide; substrate at z=0
M={}
for n,t,ox in(("M1",.42,.96),("M2",.49,1.03),("M3",.49,1.03),("M4",.49,1.03),("M5",.49,1.34)):
    M[n]=(z,z+t); z+=ox
# ox1 thickness is the whole layer that contains Metal1 (thickness .42 within .96)
E0=8.854e-3 # fF/um
def solve(layer,w,s,below=None,above=None,h=0.02,X=4.0,neighbours=1,eps=4.1):
    z0,z1=M[layer]; top=(M[above][0] if above else z1+4.0); bot=(M[below][1] if below else 0.0)
    nz=int(round((top-bot)/h))+1; nx=int(round(2*X/h))+1; x=np.linspace(-X,X,nx); zz=np.linspace(bot,top,nz)
    c=np.zeros((nz,nx),int)   # 0 free, 1 victim, 2 left, 3 right, 4 ground
    inz=(zz>=z0-1e-9)&(zz<=z1+1e-9); a=lambda lo,hi:(x>=lo-1e-9)&(x<=hi+1e-9)
    c[np.ix_(inz,a(-w/2,w/2))]=1
    if neighbours: c[np.ix_(inz,a(-w/2-s-w,-w/2-s))]=2; c[np.ix_(inz,a(w/2+s,w/2+s+w))]=3
    c[0,:]=4
    if above: c[-1,:]=4
    e=np.full((nz-1,nx-1),eps)
    if not below: e[(zz[:-1]<0.4)]=3.95; e[(zz[:-1]>=0.4)&(zz[:-1]<0.45)]=6.5
    idx=np.arange(nz*nx).reshape(nz,nx); I=[];J=[];V=[]
    # horizontal links: average of the cells above and below; vertical links: left/right
    eh=np.zeros((nz,nx-1)); eh[:-1]+=e/2; eh[1:]+=e/2; ev=np.zeros((nz-1,nx)); ev[:,:-1]+=e/2; ev[:,1:]+=e/2
    for (p,q,k) in((idx[:,:-1],idx[:,1:],eh),(idx[:-1],idx[1:],ev)):
        p,q,k=p.ravel(),q.ravel(),k.ravel(); I+=[p,q,p,q];J+=[p,q,q,p];V+=[k,k,-k,-k]
    A=sp.csr_matrix((np.concatenate(V),(np.concatenate(I),np.concatenate(J)))); cc=c.ravel(); fr=np.where(cc==0)[0]; fx=np.where(cc>0)[0]
    v=np.zeros(nz*nx); v[cc==1]=1; v[fr]=sl.spsolve(A[fr][:,fr].tocsc(),-A[fr][:,fx]@v[fx]); q=A@v
    Q={k:q[cc==k].sum()*E0 for k in(1,2,3,4)}; return Q[1],-(Q[2]+Q[3])/2,-Q[4]
def table(f,m,over):
    r=open(f).read().split(f"Metal {m} OVER {over}\n")[1].split("END DIST")[0]; d={}
    for l in r.split("\n"):
        w=l.split()
        if len(w)==4 and l[0].isdigit(): d[float(w[0])]=(float(w[1])*1e3,float(w[2])*1e3)
    return d
if __name__=="__main__":
    R="/foss/pdks/ihp-sg13g2/libs.tech/librelane/openrcx/"; P,Q=R+"IHP_rcx_patterns.rules",R+"ihp-sg13g2.nom.magic.rules"
    print("wire  below   space | total: solver  patterns   ratio  magic     ratio | coupling to one neighbour: solver  patterns  magic")
    for lay,m in (("M2",2),("M3",3)):
        for over in (0,m-1):
            a,b=table(P,m,over),table(Q,m,over)
            for s in (.21,.42,.63,1.05):
                X={.21:2.5,.42:3,.63:3,1.05:3.5}[s]
                t,c,g=solve(lay,.2,s,f"M{over}" if over else None,None,h=.01,X=X)
                p,q=a[s],b[s]; tp,tq=2*sum(p),2*sum(q)
                print(f"{lay}    {'M%d'%over if over else 'subst.':7s} {s:5.2f} |        {t:.4f}  {tp:.4f}     {tp/t:.2f}  {tq:.4f}    {tq/t:.2f}  |                            {c:.4f}  {p[0]:.4f}    {q[0]:.4f}")
