"""Collects the evidence of step 2 second try, part A (RTL 7d43014, spec v0.11) into npu_v0/reports/synth3,
prints the tables of synth3.md next to step 1b (reports/synth2) and writes the full paths of the three worst
register pairs of the controller. usage (container): synth3_tables.py <flow/runs> <reports/synth3>"""
import json, os, re, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synth_common import HERE, S, SS, die, mm, one, out, run, runs, save

O = json.load(open(f"{out}/../synth2/summary.json")); ON, OP, OQ = O["npu_c4"], O["pp_c4"], O["pp_c4_nobooth_small"]
N = run("npu_c5"); P = run("pp_c5")
for t in S:
    assert S[t]["latch"] == S[t]["unmapped"] == S[t]["check_errors"] == 0 and S[t]["sram"] == (6 if t.startswith("npu") else 0), t
    r = json.load(open(f"{runs}/{t}/resolved.json"))
    assert r["SLANG_ARGUMENTS"] == ["--keep-hierarchy"] and r["SYNTH_STRATEGY"] == "AREA 3" and r["SYNTH_BOOTH_SKIP"] is None and r["SYNTH_MUL_BOOTH"], t
    shutil.copy(one(f"{runs}/{t}/06-*/reports/keep_ffs.rpt"), f"{out}/{t}")
    open(f"{out}/{t}/ffs.txt", "w").write(subprocess.run([sys.executable, f"{HERE}/check_ffs.py", f"{runs}/{t}"], capture_output=True, text=True, check=True).stdout)
pc = lambda a, b: f"{100 * (a / b - 1):+.1f}%"
B, OB = N["split"]["blocks"], ON["split"]["blocks"]
print("== blocks: now | step 1b | change | FF now | FF step 1b")
for b in OB: print(f"| {b} | {mm(B[b]['area'])} | {mm(OB[b]['area'])} | {pc(B[b]['area'], OB[b]['area'])} | {B[b]['ff']} | {OB[b]['ff']} |")
print("std", mm(N["std_area"]), mm(ON["std_area"]), pc(N["std_area"], ON["std_area"]), "FF", N["ff"], ON["ff"], "cells", N["cells"], ON["cells"])
print("npu_pp alone", mm(P["std_area"]), "step 1b", mm(OP["std_area"]), pc(P["std_area"], OP["std_area"]), "small multipliers without Booth", mm(OQ["std_area"]), pc(P["std_area"], OQ["std_area"]))
for k in ("mul_big", "mul_small", "rest", "outside_lanes", "out.queue", "out.to_x1", "out.bias1", "out.halves", "out.other"):
    print(f"| {k} | {mm(P['split']['lane_parts'][k]['area'])} | {P['split']['lane_parts'][k]['ff']} | {mm(OP['split']['lane_parts'][k]['area'])} | {OP['split']['lane_parts'][k]['ff']} |")
print("== timing: class | kind | npu_top | npu_pp alone | worst path")
for n, v in N["cat"].items(): print(f"| {n} | {N['kinds'].get(n, '-')} | {v['slack']:+.2f} | {P['cat'][n]['slack'] if n in P['cat'] else 0:+.2f} | `{v['start']}` -> `{v['end']}` |")
low = {n: v["slack"] for n, v in N["cat"].items() if (n.startswith(("pp_", "ctrl")) or n.endswith(("_to_pp", "_to_x1", "_to_ctrl"))) and v["slack"] < 4}
print("post-processing and controller classes below +4.0:", low or "none"); print(N["ws"], N["drv"]); die("now", N["std_area"]); die("step 1b", ON["std_area"])
# the three worst register pairs of the controller, full paths, from the buffered netlist of the pre-layout STA
d = f"{runs}/npu_c5/prelayout"; q = json.load(open(f"{d}/prelayout_sta.json")); from netlist_nv0 import Netlist
X = Netlist(f"{runs}/npu_c5"); cell = {}
for c in X.cells:
    if X.is_ff(c): n, b = X.reg(c); cell[f"{n}[{b}]"] = c
w = {}; g = lambda n: re.sub(r"(\[\d+\])+$", "", n)
for sl, a, b in sorted(q["ends"]):
    if a.startswith("u_ctrl.") and b.startswith("u_ctrl."): w.setdefault((g(a), g(b)), (sl, a, b))
top = sorted(w.values())[:3]; esc = lambda n: n.replace("[", "\\[").replace("]", "\\]")
t = open(f"{d}/buffered.nom_tt_1p20v_25c.tcl").read().split("puts \"WS")[0].replace("ez130_8t_tt_1p20v_25c", "ez130_8t_ss_1p08v_125c").replace("typ_1p20V_25C", "slow_1p08V_125C")
f = f"{out}/npu_c5/paths/ctrl_worst3.rpt"; open(f, "w").close()
t += "\n".join(f"report_checks -path_delay max -from [get_pins {{{esc(cell[a])}/CK}}] -to [get_pins {{{esc(cell[b])}/D}}] -format full_clock_expanded -fields {{fanout cap slew}} -digits 3 >> {f}" for _, a, b in top) + "\nexit\n"
open(f"{d}/ctrl3.tcl", "w").write(t)
subprocess.run(["/foss/tools/openroad-librelane/bin/openroad", "-exit", "-no_init", f"{d}/ctrl3.tcl"], check=True, stdout=subprocess.DEVNULL)
print("== controller, worst 3 register pairs"); print("\n".join(f"| {s:+.3f} | {a} | {b} |" for s, a, b in top), re.findall(r"(-?[\d.]+)\s+slack", open(f).read()))
save()
