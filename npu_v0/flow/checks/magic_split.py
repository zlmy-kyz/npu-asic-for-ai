#!/usr/bin/env python3
"""Magic DRC of the whole chip, split into outside and inside the SRAM macros (sign-off definition v0.3).
usage (container): magic_split.py CHIP.rpt MACRO_ALONE.rpt LAYOUT.gds OUT.json [--top npu_top]
CHIP.rpt         LibreLane's Magic.DRC report of the routed chip (the macro is read from its GDS, not from the LEF)
MACRO_ALONE.rpt  the same Magic, same settings, on the PDK's GDS of the macro alone (checks/magic_macro.tcl)
A tile that lies completely inside a macro is moved into the coordinates of the macro and has to be in MACRO_ALONE.rpt with the same rule and
the same coordinates (0.005 um); otherwise it is one too many. A tile that touches or crosses the outline of a macro counts as outside.
count = outside + extra inside."""
import collections, json, re, sys
import klayout.db as kdb
chip, alone, gds, out = sys.argv[1:5]; top = sys.argv[sys.argv.index("--top") + 1] if "--top" in sys.argv else "npu_top"
def rd(f):
    r = collections.defaultdict(collections.Counter); rule = None; L = open(f).read().split("\n")
    for l in L[1:]:
        m = re.match(r"^\s*(-?[\d.]+)um (-?[\d.]+)um (-?[\d.]+)um (-?[\d.]+)um\s*$", l)
        if m: r[rule][tuple(round(float(x) * 1000) for x in m.groups())] += 1
        elif l.strip() and not l.startswith("---"): rule = l.strip()
    return L[0].strip(), r
n1, C = rd(chip); n2, A = rd(alone); L = kdb.Layout(); L.read(gds); T = L.cell(top); k = 1000 * L.dbu
mac = [(i.trans, i.cell.bbox()) for i in T.each_inst() if i.cell.name.startswith("RM_")]
res = {"outside": collections.Counter(), "inside": collections.Counter(), "inside_known": collections.Counter(), "inside_extra": collections.Counter()}; where = []
for rule, t in C.items():
    for q, n in t.items():
        b = kdb.Box(*[round(x / k) for x in q]); hit = next(((tr, bb) for tr, bb in mac if bb.transformed(tr).enlarged(-1).contains(b)), None)
        if hit is None: res["outside"][rule] += n; where.append(["outside", rule, q]); continue
        res["inside"][rule] += n; z = b.transformed(hit[0].inverted()); z = [round(v * k) for v in (z.left, z.bottom, z.right, z.top)]
        ok = any(all(abs(u - v) <= 5 for u, v in zip(z, w)) for w in ([tuple(z)] if tuple(z) in A[rule] else A[rule]))
        res["inside_known" if ok else "inside_extra"][rule] += n
        if not ok: where.append(["inside_extra", rule, q, z])
s = {a: sum(b.values()) for a, b in res.items()}
r = {**s, "count": s["outside"] + s["inside_extra"], "complete": n1 == top and n2.startswith("RM_") and len(mac) == 6, "macros": len(mac), "macro_alone": sum(sum(x.values()) for x in A.values()),
     "rules": {a: dict(b) for a, b in res.items()}, "where": where[:200], "macro_read_from": "GDS"}
json.dump(r, open(out, "w"), indent=1); print({a: b for a, b in r.items() if a not in ("where", "rules")}, r["rules"]); sys.exit(0 if r["complete"] and not r["count"] else 1)
