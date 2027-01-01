"""Overflow of the global routing after the last step, counted from the guides. The router's own table is from its last whole run;
steps after that change routes, and the usage in the database stays as it was.
usage (container): recount_overflow.py BASE_STEP LAST_STEP [OUT.json]     exit 1 if there is overflow or anything is missing
BASE_STEP: the last step in which the router counted. Its database holds usage and capacity of every routing cell; usage is its wires
plus a fixed part (blockages, the margin of GRT_ADJUSTMENT). fixed = usage - wires counted here from BASE_STEP's guides; then
overflow = wires counted from LAST_STEP's guides + fixed - capacity. Nets with double spacing (the clock trunks) take more than one
track; that part is in "fixed" as well, so none of them may have changed."""
import collections, json, os, subprocess, sys, tempfile
L = ["Metal2", "Metal3", "Metal4", "Metal5", "TopMetal1"]; C = 6300; base, last = sys.argv[1:3]; T = tempfile.mkdtemp()
open(f"{T}/a.tcl", "w").write(f"set T {T}\nread_db {base}/npu_top.odb\n" + """set b [ord::get_db_block]; set g [$b getGCellGrid]; set t [ord::get_db_tech]; set f [open $T/grid w]
set nx [llength [$g getGridX]]; set ny [llength [$g getGridY]]
foreach l {Metal2 Metal3 Metal4 Metal5 TopMetal1} { set L [$t findLayer $l]; for {set y 0} {$y < $ny} {incr y} { set o "$l $y"
  for {set x 0} {$x < $nx} {incr x} { append o " [$g getUsage $L $x $y] [$g getCapacity $L $x $y]" }; puts $f $o } }
close $f; set f [open $T/ndr w]; foreach n [$b getNets] { if { [$n getNonDefaultRule] ne "NULL" } { puts $f [$n getName] } }; close $f; exit
""")
subprocess.run(["/foss/tools/openroad-librelane/bin/openroad", "-exit", "-no_init", "-no_splash", f"{T}/a.tcl"], check=True, stdout=subprocess.DEVNULL)
use, cap = {}, {}
for l in open(f"{T}/grid"): a = l.split(); v = list(map(float, a[2:])); use[a[0], int(a[1])] = v[::2]; cap[a[0], int(a[1])] = v[1::2]
ndr = set(open(f"{T}/ndr").read().split())
def wires(step):
    """tracks used per routing cell (a wire over n cells crosses n - 1 borders, each counted at the lower cell), and the guides per net"""
    N = {k: [0] * len(v) for k, v in use.items()}; nets = {}
    for l in open(f"{step}/after_grt.guide"):
        p = l.split()
        if len(p) == 5: nets[n].append(l)
        elif p and p[0] not in "()": n = p[0]; nets[n] = []
    for r in nets.values():
        seen = set()
        for l in r:
            *v, m = l.split(); x0, y0, x1, y1 = (int(a) // C for a in v)
            if m not in L or (x1 - x0 < 2 and y1 - y0 < 2): continue
            seen.update((m, x, y) for x in range(x0, x1 - (x1 - x0 > 1)) for y in range(y0, y1 - (y1 - y0 > 1)))
        for m, x, y in seen: N[m, y][x] += 1
    return N, nets
a, na = wires(base); b, nb = wires(last); changed = {n for n in nb if na.get(n) != nb[n]}; bad = sorted(changed & ndr)
neg = sum(u - w < -1e-6 for k in use for u, w in zip(use[k], a[k])); before = sum(max(0, u - c) for k in use for u, c in zip(use[k], cap[k]))
over = collections.Counter(); cells = []
for k in use:
    for x, (u, w0, w1, c) in enumerate(zip(use[k], a[k], b[k], cap[k])):
        if u - w0 + w1 > c + 1e-6: over[k[0]] += u - w0 + w1 - c; cells.append((k[0], x, k[1], u - w0 + w1 - c))
r = {"overflow": round(sum(over.values())), "per_layer": {k: round(v) for k, v in over.items()}, "cells": [(m, round(x * C / 1000, 1), round(y * C / 1000, 1), v) for m, x, y, v in cells[:50]],
     "overflow_in_base": round(before), "nets": len(nb), "nets_changed": len(changed), "clock_trunks_changed": bad, "cells_with_less_usage_than_wires": neg}
if len(sys.argv) > 3: json.dump(r, open(sys.argv[3], "w"), indent=1, ensure_ascii=False)
print({k: v for k, v in r.items() if k != "cells"}, r["cells"][:5]); sys.exit(bool(r["overflow"] or bad or neg or len(nb) < 1000))
