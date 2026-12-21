"""Write a copy of the sky130_fd_sc_hd cell LEF with the ANTENNAGATEAREA line
removed from MACRO sky130_fd_sc_hd__diode_2 only (spec v0.4, "实现方式", 天线).

Why: the PDK LEF gives the antenna diode a gate area of 0.4347 um2, so the
antenna checker adds it to the gate area of every net that gets a diode and
the antenna ratio comes out too small. A diode has no gate oxide. The PDK
itself is not touched; the flow points CELL_LEFS at this copy.

The edit is cut to the diode_2 MACRO block first and must remove exactly one
line; anything else is an error (a loose regex could edit other cells).

usage: make_diode_lef.py <pdk sky130_fd_sc_hd.lef> <out.lef>
"""
import re, sys

src, dst = sys.argv[1:3]
txt = open(src).read()
m = re.search(r"^MACRO sky130_fd_sc_hd__diode_2\n.*?^END sky130_fd_sc_hd__diode_2\n", txt, re.S | re.M)
if not m:
    sys.exit("diode_2 MACRO not found")
block = m.group(0)
lines = block.splitlines(keepends=True)
hit = [l for l in lines if l.strip().startswith("ANTENNAGATEAREA")]
if len(hit) != 1:
    sys.exit(f"expected exactly 1 ANTENNAGATEAREA line in diode_2, found {len(hit)}")
new_block = "".join(l for l in lines if l is not hit[0])
out = txt[:m.start()] + new_block + txt[m.end():]
# every other ANTENNAGATEAREA in the file must be unchanged
if out.count("ANTENNAGATEAREA") != txt.count("ANTENNAGATEAREA") - 1:
    sys.exit("ANTENNAGATEAREA count outside diode_2 changed")
open(dst, "w").write(out)
print(f"removed from diode_2: {hit[0].strip()}; other ANTENNAGATEAREA lines kept: {out.count('ANTENNAGATEAREA')}")
