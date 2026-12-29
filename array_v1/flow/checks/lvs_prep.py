#!/usr/bin/env python3
"""Make the schematic side comparable with what Magic extracts.

usage: lvs_prep.py ez130_8t.cdl pe_array.pnl.v OUT_DIR   -> cells.spice, sch.v
Taken from the user's SoC (advanced-projects fd3f821, asic/pnr/lvs_prep.py);
changed: top supplies are VPWR / VGND, and both edits are counted and checked.
 1. The CDL writes transistors as primitives (M..., D...); Magic writes
    subcircuit calls (X...). Same models, same parameters.
 2. The cells have separate well pins VNW / VPW that the routed Verilog does
    not mention. In the layout the tap cells tie them to the rails, so they are
    tied here. If taps were missing, the layout side would have floating wells
    and LVS would fail.
 3. FILLER* and WELLTAP hold no devices; Magic drops them, so they are left out.
"""
import re, sys
cdl, v, o = sys.argv[1:4]
t = re.sub(r"\n\+\s*", " ", open(cdl).read()); out = []; well = set(); empty = set(); cells = set(); cur = None
for l in t.split("\n"):
    m = re.match(r"\.SUBCKT (\S+) (.*)", l)
    if m:
        cur = m[1]; empty.add(cur); cells.add(cur)
        if "VNW" in m[2].split(): well.add(cur)
    if re.match(r"M\S+ ", l): l = "X" + re.sub(r"\bm=1\b ", "", l); empty.discard(cur)
    elif re.match(r"D\S+ ", l): l = "X" + re.sub(r"\bm=1\b | a=\S+| p=\S+", "", l); empty.discard(cur)
    out.append(l)
open(o + "/cells.spice", "w").write("\n".join(out))
s = open(v).read()
n_inst = 0; n_tie = 0; n_drop = 0; n_fill = 0
def fix(m):
    global n_inst, n_tie, n_drop, n_fill
    c = m[1]
    if c.startswith("FILLER"):       # not in the CDL at all; no devices in the layout (Magic drops them)
        assert c not in cells; n_drop += 1; n_fill += 1; return "\n"
    if c not in well: return m[0]
    if c in empty: n_drop += 1; return "\n"
    n_inst += 1; n_tie += 1
    return f"\n {c} {m[2]}(.VNW(VPWR), .VPW(VGND), {m[3]};"
s = re.sub(r"\n\s*([A-Z][A-Z0-9]*) (\\\S+\s+|\S+\s*)\(\s*(\.[^;]*);", fix, s)
left = [c for c in re.findall(r"\n\s*([A-Z][A-Z0-9]*) (?:\\\S+\s+|\S+\s*)\(", s) if c in empty or c.startswith("FILLER")]
assert not left, left[:3]
assert s.count(".VNW(VPWR)") == n_tie
open(o + "/sch.v", "w").write(s)
print(f"cells without devices left out: {sorted(empty)} ({n_drop - n_fill} instances)")
print(f"FILLER cells left out (not in the CDL): {n_fill}")
print(f"instances with wells tied: {n_tie}")
