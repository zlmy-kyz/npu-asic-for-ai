#!/usr/bin/env python3
"""Clock trunk nets of a global routing: routed length against half of the box around the route's ends.
usage (container): clock_detours.py GUIDE [n]      prints totals per tree level and the n nets with the longest extra way"""
import collections, re, sys
S = 6300; G = collections.defaultdict(list); n = None
for l in open(sys.argv[1]):
    w = l.split()
    if len(w) == 1 and w[0] not in "()": n = w[0].replace("\\", "")
    elif len(w) == 5 and n.startswith("clknet_") and "leaf_" not in n.replace("__leaf_clk", ""): G[n].append(tuple(map(int, w[:4])))
R = []
for n, r in G.items():
    x0, y0 = r[0][0] % S, r[0][1] % S; c = {(i, j) for a, b, p, q in r for i in range((a - x0) // S, (p - x0) // S) for j in range((b - y0) // S, (q - y0) // S)}
    N = lambda q: sum((q[0] + d, q[1] + e) in c for d, e in ((1, 0), (-1, 0), (0, 1), (0, -1)))
    e = [q for q in c if N(q) <= 1] or list(c); h = max(q[0] for q in e) - min(q[0] for q in e) + max(q[1] for q in e) - min(q[1] for q in e)
    R.append((len(c) - 1 - h, len(c) - 1, h, n))
L = collections.defaultdict(lambda: [0, 0, 0])
for d, l, h, n in R: k = re.match(r"clknet_(\d+)", n)[1]; L[k][0] += 1; L[k][1] += l * S / 1e6; L[k][2] += h * S / 1e6
for k, v in sorted(L.items(), key=lambda q: int(q[0])): print(f"level {k}: {v[0]} nets, route {v[1]:.1f} mm, half perimeter {v[2]:.1f} mm")
for d, l, h, n in sorted(R, reverse=True)[:int(sys.argv[2]) if len(sys.argv) > 2 else 8]: print(f"{n} | route {l * S / 1000:.0f} um | half perimeter {h * S / 1000:.0f} um | extra {d * S / 1000:.0f} um")
