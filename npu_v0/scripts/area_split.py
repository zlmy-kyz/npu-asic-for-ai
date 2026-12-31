"""Area and flip-flops of a synthesised netlist, split by block and, inside the
post-processing lanes, by function. usage (container): area_split.py <run> <out.json>

A cell belongs to the block its instance name starts with. Inside pp_lane a
combinational cell belongs to a multiplier if every register it reaches is one
of that multiplier's registers:
  mul_big    x1 * m1, up to and including p_lo2, p_hi2, p3
  mul_small  small7 * m_in, up to and including sp8
  rest       everything else in the lane
In the RTL of 7d43014 (spec v0.11) mul_big ends with hi4 and mul_small with r9: both include
their first rounding, which belonged to "rest" before.
Outside the lanes (4-lane version), in the same way:
  out.queue      the waiting rows and the selectors in front of them
  out.to_x1      selectors that feed stage 1 of the lanes: the queue, out_c, the average
  out.bias1      the bias that is chosen early, with its 8:1 selector
  out.halves     old_lo, old_hi, q_first: words used or built in two halves
  out.other      parameters, pooling, control, and cells that serve several of these
"""
import collections, json, re, sys
from netlist_nv0 import Netlist, cell_areas, SRAM

BIG, SMALL = {"p_lo2", "p_hi2", "p3"}, {"sp8"}
run, out = sys.argv[1:3]
A = cell_areas(); N = Netlist(run); C = N.cells
unknown = {c["type"] for c in C.values()} - set(A)
assert not unknown, unknown
# full precision liberty area; nothing may be lost
tot = sum(A[c["type"]] for c in C.values())
LANE = re.compile(r"^(?:(u_pp)\.)?g_lane\[(\d+)\]\.u_lane\.")


def block(c):
    m = re.match(r"^(u_\w+?)\.", c); return m.group(1) if m else "top"


reg = {c: N.reg(c) for c in C if N.is_ff(c)}
local = lambda c: re.sub(r"(\[\d+\])+$", "", reg[c][0].rsplit(".", 1)[-1])
# endpoints reached by every combinational cell (fan-out cone up to the next register)
drv = {}
sinks = collections.defaultdict(list)
for c, v in C.items():
    for p, bits in v["connections"].items():
        for b in bits:
            if not isinstance(b, int): continue
            if v["port_directions"][p] == "output": drv[b] = c
            else: sinks[b].append(c)
outs = {b for p in N.mod["ports"].values() if p["direction"] == "output" for b in p["bits"]}
memo = {}
sys.setrecursionlimit(100000)


def reach(c):
    if c in memo: return memo[c]
    memo[c] = frozenset(); r = set()
    for p, bits in C[c]["connections"].items():
        if C[c]["port_directions"][p] != "output": continue
        for b in bits:
            if b in outs: r.add("PORT")
            for s in sinks.get(b, ()): r |= {local(s)} if s in reg else {"SRAM"} if N.is_mem(s) else reach(s)
    memo[c] = frozenset(r); return memo[c]


OUT = {"queue": {"queue"}, "to_x1": {"x1"}, "bias1": {"bias1"}, "halves": {"old_lo", "old_hi", "old", "q_first", "pw_data"}}


def out_part(c):
    r = {local(c)} if c in reg else reach(c)
    return "out." + next((n for n, s in OUT.items() if r and r <= s), "other")


def part(c):
    r = {local(c)} if c in reg else reach(c)
    return "mul_big" if r and r <= BIG else "mul_small" if r and r <= SMALL else "rest"


if any(local(c) == "a0" for c in reg):         # RTL 7d43014: other stages, the rounding is part of the multiplication
    BIG, SMALL = {"s2", "c2", "s3", "c3", "hi4"}, {"s8", "c8", "neg8", "r9"}; OUT["to_x1"] = {"a0", "b0"}
res = {"run": run, "netlist": N.verilog, "area_total": tot, "blocks": {}, "lane_parts": {}, "ff_registers": {}}
B = collections.defaultdict(lambda: {"cells": 0, "area": 0.0, "ff": 0, "ff_area": 0.0, "sram": 0, "sram_area": 0.0})
L = collections.defaultdict(lambda: {"cells": 0, "area": 0.0, "ff": 0, "ff_area": 0.0})
R = collections.defaultdict(set)
for c, v in C.items():
    a = A[v["type"]]; keys = [B[block(c)]]
    m = LANE.match(c)
    if m: keys += [L[part(c)], L[f"lane{m.group(2)}"], L[f"lane{m.group(2)}.{part(c)}"]]
    elif block(c) == "u_pp" or N.top == "npu_pp": keys += [L["outside_lanes"], L[out_part(c)]]
    for k in keys:
        if v["type"] == SRAM: k["sram"] += 1; k["sram_area"] += a; continue
        k["cells"] += 1; k["area"] += a
        if c in reg: k["ff"] += 1; k["ff_area"] += a
    if c in reg: R[reg[c][0]].add(reg[c][1])
res["blocks"] = B; res["lane_parts"] = L
res["ff_registers"] = {n: [len(b), min(b), max(b)] for n, b in sorted(R.items())}
res["ff_total"] = len(reg); res["ff_types"] = sorted({C[c]["type"] for c in reg})
res["sram_total"] = sum(N.is_mem(c) for c in C)
assert abs(tot - sum(b["area"] + b["sram_area"] for b in B.values())) < 1e-3 and len(reg) == sum(b["ff"] for b in B.values())
json.dump(res, open(out, "w"), indent=1)
f = lambda n, b: print(f"{n:24s} cells {b['cells']:7d} area {b['area']:12.1f} ff {b['ff']:6d} ff_area {b['ff_area']:10.1f} sram {b.get('sram', 0)} {b.get('sram_area', 0):.1f}")
print(f"{N.top} total area {tot:.1f} ff {len(reg)} sram {res['sram_total']}")
for n, b in sorted(B.items()): f(n, b)
for n, b in sorted(L.items()): f("  " + n, b)
