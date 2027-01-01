#!/usr/bin/env python3
"""Registers of a layout against the synthesis netlist, instance by instance: nothing lost, nothing added, and the copies
made on purpose (m1, m_in, e4, s_in, half_l, wait_l of the four post-processing lanes) all there. Also counts the cells that
repair added. usage (container): layout_ffs.py <run> LAYOUT.odb OUT.json"""
import collections, json, os, subprocess, sys, tempfile
from netlist_nv0 import Netlist
run, odb, out = sys.argv[1:4]; N = Netlist(run); T = tempfile.mkdtemp()
syn = {c for c in N.cells if N.is_ff(c)}; WANT = ("m1", "m_in", "e4", "s_in", "half_l", "wait_l")
cp = {c for c in syn if N.reg(c)[0].startswith("u_pp.g_lane[") and N.reg(c)[0].split(".")[-1] in WANT}
open(T + "/a.tcl", "w").write(f"read_db {os.path.abspath(odb)}\nset f [open {T}/d w]\n" + r"""foreach i [[ord::get_db_block] getInsts] { set m [$i getMaster]; puts $f "[$i getName] [$m getName] [expr {1e-6 * [$m getWidth] * [$m getHeight]}]" }
close $f
exit
""")
subprocess.run(["openroad", "-exit", "-no_splash", T + "/a.tcl"], check=True, stdout=subprocess.DEVNULL)
lay, ram, add = set(), 0, collections.defaultdict(lambda: [0, 0.0])
for l in open(T + "/d"):
    n, m, a = l.split(); n = n.replace("\\", "")
    if m.startswith("DFF"): lay.add(n)
    if m.startswith("RM_"): ram += 1
    for p in ("hold", "clkbuf", "clkload", "wire", "max_cap", "max_length", "load_slew", "fanout", "ANTENNA", "rebuffer", "split", "place", "input", "output", "delaybuf"):
        if n.startswith(p) and n[len(p):].lstrip("_").split("_")[0].isdigit(): add[p][0] += 1; add[p][1] += float(a); break
syn = {x.replace("\\", "") for x in syn}; cp = {x.replace("\\", "") for x in cp}
r = {"ffs": len(lay), "synthesis": len(syn), "lost": sorted(syn - lay)[:10], "added_ffs": sorted(lay - syn)[:10], "srams": ram, "copies_wanted": len(cp), "copies": len(cp & lay),
     "added": {k: [v[0], round(v[1], 1)] for k, v in sorted(add.items())}}
json.dump(r, open(out, "w"), indent=1); print(json.dumps(r)); sys.exit(lay != syn or ram != 6 or len(cp) != 296)
