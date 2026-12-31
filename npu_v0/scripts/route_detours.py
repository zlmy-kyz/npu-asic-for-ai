"""Nets whose global route is much longer than needed: longer than 2x the half perimeter of their pins + 600 um.
usage (container): route_detours.py <global routing step folder>   (needs npu_top.odb and after_grt.guide)"""
import collections, os, subprocess, sys, tempfile
d = sys.argv[1]; T = tempfile.mkdtemp()
open(f"{T}/a.tcl", "w").write(f"read_db {d}/npu_top.odb\nset f [open {T}/bb w]\n" + """foreach n [[ord::get_db_block] getNets] { if {[$n getSigType] in {POWER GROUND}} continue
  set b [$n getTermBBox]; puts $f "[$n getName] [$n getSigType] [$b xMin] [$b yMin] [$b xMax] [$b yMax]" }
close $f; exit
""")
subprocess.run(["/foss/tools/openroad-librelane/bin/openroad", "-exit", "-no_init", f"{T}/a.tcl"], check=True, stdout=subprocess.DEVNULL)
bb = {}
for l in open(f"{T}/bb"): p = l.split(); bb[p[0].replace("\\", "")] = (p[1], *map(int, p[2:]))
G = collections.defaultdict(list); n = None
for l in open(f"{d}/after_grt.guide"):
    p = l.split()
    if len(p) == 5: G[n].append((*map(int, p[:4]), p[4]))
    elif p and p[0] not in "()": n = p[0].replace("\\", "")
big = []; tot = 0
for n, r in G.items():
    L = sum(max(c - a, e - b) - 6300 for a, b, c, e, _ in r); tot += L  # one routing cell is 6.3 um
    if n not in bb: continue
    t, a, b, c, e = bb[n]; h = c - a + e - b
    if L > 2 * h + 600000: big.append((L / 1000, h / 1000, t, n, (a // 1000, b // 1000, c // 1000, e // 1000)))
big.sort(reverse=True); assert len(G) > 1000
print(f"nets {len(G)}, routed length {tot / 1e9:.2f} m; longer than 2x half perimeter + 600 um: {len(big)}, together {sum(x[0] for x in big) / 1000:.0f} mm, clock nets {sum(x[2] == 'CLOCK' for x in big)}")
print("route um | half perimeter um | type | net | box of its pins (um)")
for x in big[:10]: print(f"{x[0]:.0f} | {x[1]:.0f} | {x[2]} | {x[3]} | {x[4]}")
print("where (300 um squares, lower left corner):", collections.Counter((x[4][0] // 300 * 300, x[4][1] // 300 * 300) for x in big).most_common(6))
