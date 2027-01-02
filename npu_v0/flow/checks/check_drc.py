#!/usr/bin/env python3
"""usage: check_drc.py OUT.json A.rpt A.log B.rpt B.log     two runs of check_drc.tcl on the same layout with different tiles
A violation counts if both runs report it (same rule, layer and nets, boxes that touch). count is null if a run did not end."""
import collections, json, os, re, sys


def rd(p):
    return [(a, l, tuple(sorted(re.findall(r"(?:net|inst|obs|via|cell):\S+", s))), tuple(map(float, (x1, y1, x2, y2)))) for a, s, x1, y1, x2, y2, l in
            re.findall(r"violation type: (.*)\n\s*srcs: (.*)\n\s*bbox = \(([-\d.]+), ([-\d.]+)\) - \(([-\d.]+), ([-\d.]+)\) on Layer (\S+)", open(p).read())]


out, a, al, b, bl = sys.argv[1:]; done = all("CHECK_DONE" in open(x).read() for x in (al, bl))
A, B = (rd(p) if os.path.exists(p) else [] for p in (a, b))
for p, v in ((a, A), (b, B)):
    if os.path.exists(p) and open(p).read().count("violation type") != len(v): sys.exit("cannot read " + p)
same = lambda u, v: u[:3] == v[:3] and u[3][0] <= v[3][2] and v[3][0] <= u[3][2] and u[3][1] <= v[3][3] and v[3][1] <= u[3][3]
both = [u for u in A if any(same(u, v) for v in B)]; kinds = lambda v: dict(collections.Counter(f"{x[0]} {x[1]}" for x in v))
j = {"count": len(both) if done else None, "complete": done, "violations": both, "first tiles": kinds(A), "second tiles": kinds(B)}
json.dump(j, open(out, "w"), indent=1); print({k: v for k, v in j.items() if k != "violations"}); [print(*x) for x in both[:20]]; sys.exit(2 if not done else 1 if both else 0)
