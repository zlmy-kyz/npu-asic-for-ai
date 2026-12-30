import sys
rd=lambda f:{a.rsplit(" ",1)[0]:float(a.rsplit(" ",1)[1]) for a in open(f) if a.strip()}
e=rd("e_r1/est_hold.txt"); f1=rd("fin_max_ff.txt"); f2=rd("fin_min_ff.txt"); f={k:min(f1[k],f2[k]) for k in f1}
for d in sys.argv[1:]:
    n=rd(d+"/est_hold.txt"); k=[x for x in n if x in e and x in f and f[x]<0.6]
    p=sorted(((n[x]+f[x]-e[x]),n[x],f[x]-e[x],x) for x in k); print(d,"est min",round(min(n.values()),3),"predicted worst",[tuple(round(v,3) for v in a[:3])+(a[3],) for a in p[:6]],"pred<0:",sum(a[0]<0 for a in p),"<.02:",sum(a[0]<.02 for a in p))
