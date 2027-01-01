#!/usr/bin/env python3
"""Is every power pin of every SRAM macro on the power grid?
usage (container): macro_power.py LAYOUT.odb OUT.json [--break <macro>/<pin>]
For every macro and each of VDD!, VDDARRAY!, VSS!: the pin belongs to the right net, and every Metal4 shape of the pin that is
long enough to be a supply stripe (> 20 um) carries at least one Via4 of that net. Whether the grid above is in one piece is
checked by power_grid.sh (check_power_grid looks at the whole net). --break deletes the vias on one pin (counter-example) and
writes the changed layout next to OUT.json."""
import json, os, re, subprocess, sys, tempfile
odb, out = map(os.path.abspath, sys.argv[1:3]); brk = sys.argv[4] if len(sys.argv) > 4 else ""; NET = {"VDD!": "VPWR", "VDDARRAY!": "VPWR", "VSS!": "VGND"}
T = tempfile.mkdtemp(); open(T + "/a.tcl", "w").write(f"read_db {odb}\nset f [open {T}/d w]\n" + r"""
set b [ord::get_db_block]
foreach i [$b getInsts] { if {![string match "RM_*" [[$i getMaster] getName]]} continue
  puts $f "M [$i getName]"
  foreach t [$i getITerms] { set n [[$t getMTerm] getName]; if {$n ni {VDD! VDDARRAY! VSS!}} continue
    set net [$t getNet]; puts $f "T $n [expr {$net eq "NULL" ? "-" : [$net getName]}]"
    set B [$i getBBox]; set o [$i getOrient]; if {$o ni {R0 MX}} { puts "orientation $o is not handled"; exit 1 }
    foreach p [[$t getMTerm] getMPins] { foreach g [$p getGeometry] { if {[$g isVia] || [[$g getTechLayer] getName] ne "Metal4"} continue; set x0 [expr {[$B xMin] + [$g xMin]}]; set x1 [expr {[$B xMin] + [$g xMax]}]
      if {$o eq "R0"} { set y0 [expr {[$B yMin] + [$g yMin]}]; set y1 [expr {[$B yMin] + [$g yMax]}] } else { set y0 [expr {[$B yMax] - [$g yMax]}]; set y1 [expr {[$B yMax] - [$g yMin]}] }
      puts $f "R $x0 $y0 $x1 $y1" } } } }
foreach n {VPWR VGND} { foreach w [[$b findNet $n] getSWires] { foreach s [$w getWires] { if {![$s isVia]} continue
  set v [expr {[$s getTechVia] ne "NULL" ? [$s getTechVia] : [$s getBlockVia]}]
  if {[[$v getBottomLayer] getName] eq "Metal4"} { puts $f "V $n [$s xMin] [$s yMin] [$s xMax] [$s yMax]" } } } }
close $f
""" + "exit\n")
OR = ["/foss/tools/openroad-librelane/bin/openroad", "-exit", "-no_init"]; subprocess.run(OR + [T + "/a.tcl"], check=True, stdout=subprocess.DEVNULL)
mac = {}; via = {"VPWR": [], "VGND": []}
for l in open(T + "/d"):
    w = l.split()
    if w[0] == "M": cur = mac.setdefault(w[1].replace("\\", ""), {})
    elif w[0] == "T": pin = cur[w[1]] = {"net": w[2], "shapes": []}
    elif w[0] == "R": pin["shapes"].append(tuple(map(int, w[1:])))
    else: via[w[1]].append(tuple(map(int, w[2:])))
def hit(r, v): return v[0] < r[2] and v[2] > r[0] and v[1] < r[3] and v[3] > r[1]
if brk:
    m, p = brk.rsplit("/", 1); gone = [v for v in via[NET[p]] if any(hit(r, v) for r in mac[m][p]["shapes"])]; assert gone; S = set(gone); via[NET[p]] = [v for v in via[NET[p]] if v not in S]
    open(T + "/b.tcl", "w").write(f"read_db {odb}\nset n 0\narray set k {{{' '.join('%d,%d,%d,%d 1' % v for v in gone)}}}\n" + "foreach w [[[ord::get_db_block] findNet " + NET[p] + r"""] getSWires] { foreach s [$w getWires] { if {![$s isVia]} continue
  set v [expr {[$s getTechVia] ne "NULL" ? [$s getTechVia] : [$s getBlockVia]}]; if {[[$v getBottomLayer] getName] ne "Metal4"} continue
  if {[info exists k([$s xMin],[$s yMin],[$s xMax],[$s yMax])]} { odb::dbSBox_destroy $s; incr n } } }
""" + f"write_db {os.path.dirname(out)}/broken.odb\nputs \"deleted $n vias on {m}/{p}\"\nexit\n")
    print(subprocess.run(OR + [T + "/b.tcl"], check=True, capture_output=True, text=True).stdout.splitlines()[-1])
res = {}; bad = []
for m, P in sorted(mac.items()):
    for p, net in NET.items():
        q = P.get(p); k = f"{m}/{p}"
        if not q or q["net"] != net: bad.append(f"{k} on net {q and q['net']}"); continue
        long = [r for r in q["shapes"] if max(r[2] - r[0], r[3] - r[1]) > 20000]; n = [sum(hit(r, v) for v in via[net]) for r in long]
        res[k] = {"net": net, "stripes": len(long), "stripes_without_via": n.count(0), "vias": sum(n), "other_metal4_shapes": len(q["shapes"]) - len(long)}
        if not n or 0 in n: bad.append(f"{k}: {n.count(0)} of {len(long)} stripes without a via")
json.dump({"complete": len(mac) == 6 and len(res) + sum("on net" in b for b in bad) == 18, "count": len(bad), "bad": bad, "macros": len(mac), "pins": res}, open(out, "w"), indent=1)
print("macros", len(mac), "pins on the grid", len(res), "not connected:", len(bad), bad[:4])
for k, r in list(res.items())[:3]: print(k, r)
