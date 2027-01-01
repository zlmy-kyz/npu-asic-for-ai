#!/usr/bin/env python3
"""The global route from the clock buffer to each SRAM clock pin: length of the way the wire really takes against the direct way.
usage (container): macro_clock_path.py LAYOUT.odb GUIDE"""
import collections, heapq, os, subprocess, sys, tempfile
odb, guide = sys.argv[1:3]; T = tempfile.mkdtemp()
open(T + "/a.tcl", "w").write(f"read_db {os.path.abspath(odb)}\n" + r"""foreach m [[ord::get_db_block] getInsts] { if {![string match RM_* [[$m getMaster] getName]]} continue
  set it [$m findITerm A_CLK]; set n [$it getNet]; lassign [$it getAvgXY] a x y
  foreach t [$n getITerms] { if {[$t isOutputSignal]} { lassign [$t getAvgXY] b u v; puts "CK [$m getName] [$n getName] $x $y $u $v [llength [$n getITerms]]" } } }
exit
""")
o = subprocess.run(["openroad", "-exit", "-no_splash", T + "/a.tcl"], capture_output=True, text=True).stdout
C = [l.split()[1:] for l in o.splitlines() if l.startswith("CK ")]; G = collections.defaultdict(list); n = None; want = {c[1] for c in C}
for l in open(guide):
    w = l.split()
    if len(w) == 1 and w[0] not in "()": n = w[0].replace("\\", "")
    elif len(w) == 5 and n in want: G[n].append(tuple(map(int, w[:4])))
S = 6300
for m, n, x, y, u, v, k in C:
    x, y, u, v = (float(z) for z in (x, y, u, v)); E = collections.defaultdict(set); cells = set(); x0 = G[n][0][0] % S; y0 = G[n][0][1] % S
    for a, b, c, d in G[n]:
        p = [(i, j) for i in range((a - x0) // S, (c - x0) // S) for j in range((b - y0) // S, (d - y0) // S)]; cells |= set(p)
        for q, r in zip(p, p[1:]):
            if abs(q[0] - r[0]) + abs(q[1] - r[1]) == 1: E[q].add(r); E[r].add(q)
    near = lambda X, Y: min(cells, key=lambda c: abs(c[0] * S + x0 + S / 2 - X) + abs(c[1] * S + y0 + S / 2 - Y)); s, t = near(u, v), near(x, y); D = {s: 0}; H = [(0, s)]
    while H:
        d, c = heapq.heappop(H)
        if d > D[c]: continue
        for e in E[c]:
            if d + S < D.get(e, 1e18): D[e] = d + S; heapq.heappush(H, (d + S, e))
    print(f"{m.replace(chr(92), '')} | net {n} | pins {k} | direct {(abs(x - u) + abs(y - v)) / 1000:.0f} um | along the wire {D.get(t, float('nan')) / 1000:.0f} um | whole net {(len(cells) - 1) * S / 1000:.0f} um")
