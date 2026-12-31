"""Collects the evidence of step 1b (4 lanes, RTL eb5bdc8) into npu_v0/reports/synth2 and prints
the tables of synth2.md, next to the 8-lane numbers of reports/synth1/summary.json.
usage (container): synth2_tables.py <flow/runs> <reports/synth2>"""
import json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synth_common import S, SS, die, lanes, mm, run, runs, one, out, save

O = json.load(open(f"{out}/../synth1/summary.json")); ON, OP = O["npu"], O["pp"]
N = run("npu_c4"); P = run("pp_c4"); Q = run("pp_c4_nobooth_small")
for t in S:
    assert S[t]["latch"] == S[t]["unmapped"] == S[t]["check_errors"] == 0 and S[t]["sram"] == (6 if t.startswith("npu") else 0), t
    r = json.load(open(f"{runs}/{t}/resolved.json"))
    assert r["SLANG_ARGUMENTS"] == ["--keep-hierarchy"] and r["SYNTH_STRATEGY"] == "AREA 3", t
assert lanes(N) == lanes(P) == lanes(Q) == 4 and lanes(OP) == 8
B, OB = N["split"]["blocks"], ON["split"]["blocks"]; L, LP, LO, LQ = N["split"]["lane_parts"], P["split"]["lane_parts"], OP["split"]["lane_parts"], Q["split"]["lane_parts"]
pc = lambda a, b: f"{100 * (a / b - 1):+.1f}%"
print("\n== blocks: now | share | 8 lanes | change | FF RTL | FF expected | FF now | diff")
RTL = {"u_pp": (3493, 3425), "u_array": (7084, 6956), "u_buf": (1035, 995), "u_ctrl": (535, 535), "u_dma": (433, 434), "u_regs": (345, 328), "top": (1, 1)}
assert sum(v[0] for v in RTL.values()) == 12926 and sum(v[1] for v in RTL.values()) == 12674
for b, (x, e) in RTL.items():
    print(f"| `{b}` | {mm(B[b]['area'])} | {100 * B[b]['area'] / N['std_area']:.1f}% | {mm(OB[b]['area'])} | {pc(B[b]['area'], OB[b]['area'])} | {x} | {e} | {B[b]['ff']} | {B[b]['ff'] - e:+d} |")
sram = B["u_buf"]["sram_area"]
print("std", mm(N["std_area"]), mm(ON["std_area"]), pc(N["std_area"], ON["std_area"]), "sram", mm(sram), "total", mm(N["std_area"] + sram), mm(ON["std_area"] + sram), "ff", N["ff"], "sram macros", N["sram"], "cells", N["cells"], "pp alone", P["ff"])
print("\n== npu_pp alone: area | share | one lane | FF | 8 lanes | inside npu_top | small multiplier without Booth")
for k in ("mul_big", "mul_small", "rest", "outside_lanes", "out.queue", "out.to_x1", "out.bias1", "out.halves", "out.other"):
    print(f"| {k} | {mm(LP[k]['area'])} | {100 * LP[k]['area'] / P['std_area']:.1f}% | {LP[k]['area'] / lanes(P):.0f} | {LP[k]['ff']} | {LP[k]['ff_area']:.0f} | {mm(LO[k]['area']) if k in LO else '-'} | {mm(L[k]['area'])} | {mm(LQ[k]['area'])} |")
print("total", mm(P["std_area"]), mm(OP["std_area"]), pc(P["std_area"], OP["std_area"]), "inside", mm(B["u_pp"]["area"]), "no Booth", mm(Q["std_area"]), round(Q["std_area"] - P["std_area"]))
shutil.copy(one(f"{runs}/pp_c4_nobooth_small/06-*/reports/booth_skip.rpt"), f"{out}/pp_c4_nobooth_small")
print("booth_skip:", open(one(f"{runs}/pp_c4_nobooth_small/06-*/reports/booth_skip.rpt")).read().split())
print("\n== timing: npu now | npu 8 lanes | pp alone now | pp alone 8 lanes | pp, small multiplier without Booth")
f = lambda c, n: f"{c[n]['slack']:+.2f}" if n in c else "-"
for n, v in N["cat"].items():
    print(f"| {n} | {N['kinds'].get(n, '-')} | {v['slack']:+.2f} | {f(ON['cat'], n)} | {f(P['cat'], n)} | {f(OP['cat'], n)} | {f(Q['cat'], n)} | `{v['start']}` → `{v['end']}` |")
print(N["ws"], N["drv"], "\n", P["ws"], P["drv"])
print("\n== die"); die("4 lanes", N["std_area"]); die("8 lanes", ON["std_area"])
v1 = 62681                                    # cells of the synthesised array v1, array_v1/reports/synth8/area_3/stat.rpt
print(f"flow time without Magic DRC, scaled by cells from 114 min (n8_r3): {114 * N['cells'] / v1 / 60:.1f} h (8 lanes {114 * ON['cells'] / v1 / 60:.1f} h)")
S["memories"] = N["memories_mapped"]; save(); print(S["memories"])
