"""Collects the evidence of step 1 (8 lanes) into npu_v0/reports/synth1 and prints the tables of
synth1.md. usage (container): synth1_tables.py <flow/runs> <reports/synth1>"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synth_common import S, SS, die, lanes, mm, run, save

N = run("npu"); P = run("pp"); N2 = run("npu_area2"); P2 = run("pp_area2")
run("lane", sta=False)
for t in ("part_big", "part_small", "part_rest", "part_big_area2", "part_small_area2", "part_big_nobooth", "part_small_nobooth", "part_big_nobooth_area2", "part_small_nobooth_area2"): run(t, False, False)
for t in ("npu", "pp", "npu_area2", "pp_area2"):
    assert S[t]["latch"] == S[t]["unmapped"] == S[t]["check_errors"] == 0 and S[t]["sram"] == (6 if t.startswith("npu") else 0), t
B, B2 = N["split"]["blocks"], N2["split"]["blocks"]; L, L2 = N["split"]["lane_parts"], N2["split"]["lane_parts"]
print("\n== blocks"); RTL = {"u_array": (7084, 6956), "u_buf": (1035, 995), "u_ctrl": (534, 534), "u_dma": (433, 430), "u_pp": (3597, 3597), "u_regs": (345, 329), "top": (1, 1)}
for b in ("u_pp", "u_array", "u_buf", "u_ctrl", "u_dma", "u_regs", "top"):
    print(f"| `{b}` | {mm(B[b]['area'])} | {100 * B[b]['area'] / N['std_area']:.1f}% | {B[b]['cells']} | {mm(B2[b]['area'])} | {RTL[b][0]} | {RTL[b][1]} | {B[b]['ff']} | {B[b]['ff'] - RTL[b][1]:+d} |")
sram = B["u_buf"]["sram_area"]
print("std", mm(N["std_area"]), "sram", mm(sram), "total", mm(N["std_area"] + sram), "| area2 std", mm(N2["std_area"]), "ff", N["ff"], N2["ff"])
print("\n== post-processing (inside npu_top | alone | alone, AREA 2)"); LP, LP2 = P["split"]["lane_parts"], P2["split"]["lane_parts"]
for k in ("mul_big", "mul_small", "rest", "outside_lanes"):
    print(f"| {k} | {mm(LP[k]['area'])} | {100 * LP[k]['area'] / P['std_area']:.1f}% | {LP[k]['area'] / lanes(P):.0f} | {LP[k]['ff']} | {mm(LP2[k]['area'])} | {mm(L[k]['area'])} |")
print("total", mm(P["std_area"]), mm(P2["std_area"]), mm(B["u_pp"]["area"]), "ff", P["ff"])
print("\n== parts");
for t in S:
    if t.startswith(("part", "lane")): print(t, S[t]["strategy"], S[t]["booth"], round(S[t]["std_area"], 1), S[t]["ff"])
print("\n== timing (npu | pp alone | npu AREA 2)")
for n, v in N["cat"].items():
    q = P["cat"].get(n); q2 = N2["cat"].get(n)
    print(f"| {n} | {N['kinds'].get(n, '-')} | {v['slack']:+.2f} | {q and format(q['slack'], '+.2f')} | {q2['slack']:+.2f} | `{v['start']}` → `{v['end']}` |")
print(N["ws"], N["drv"], "\n", P["ws"], P["drv"], "\n", N2["ws"])
print("\n== die"); die("AREA 3", N["std_area"]); die("AREA 2", N2["std_area"])
S["memories"] = N["memories_mapped"]
save(); print(S["memories"])
