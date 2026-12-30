"""Collects the evidence of step 1 into npu_v0/reports/synth1 and prints the tables of
synth1.md. usage (container): synth1_tables.py <flow/runs> <reports/synth1>
Stops if a run, an STA corner or a check is missing: nothing is made from partial data."""
import glob, gzip, json, math, os, re, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
SS = "nom_ss_1p08v_125c"
runs, out = map(os.path.abspath, sys.argv[1:3]); os.makedirs(out, exist_ok=True)
one = lambda p: glob.glob(p)[0]
area = lambda t: float(re.search(r"Chip area for module .*?: ([\d.]+)", open(one(f"{runs}/{t}/06-*/reports/stat.rpt")).read()).group(1))
S = {}


def run(t, sta=True, split=True):
    d = f"{runs}/{t}"; o = f"{out}/{t}"; os.makedirs(o, exist_ok=True)
    assert open(f"{runs}/../logs/{t}.exit").read().strip() == "0", t
    r = json.load(open(f"{d}/resolved.json")); m = json.load(open(one(f"{d}/*-openroad-staprepnr/state_out.json")))["metrics"]
    log = open(one(f"{d}/06-*/ez130-synthesis.log")).read()
    assert "generic abc pass skipped" in log and r["SYNTH_HIERARCHY_MODE"] == "deferred_flatten" and "SYNTHESIS" in r["VERILOG_DEFINES"], t
    nl = [f for f in glob.glob(f"{d}/06-*/*.nl.v") if "hierarchy" not in f][0]; txt = open(nl).read()
    s = {"strategy": r["SYNTH_STRATEGY"], "booth": r["SYNTH_MUL_BOOTH"], "std_area": area(t),
         "ff": len(re.findall(r"^\s*DFF\w+\s", txt, re.M)), "sram": len(re.findall(r"^\s*RM_IHPSG13_1P_1024x64_c2_bm_bist\s", txt, re.M)),
         "latch": len(re.findall(r"^\s*(?:LAT\w+|CG\w+|\\?\$_DLATCH\w*)\s+\S+\s*\(", txt, re.M)),
         "unmapped": m["design__instance_unmapped__count"], "check_errors": m["synthesis__check_error__count"], "cells": m["design__instance__count"],
         "memories_mapped": sorted(set(re.sub(r"\[\d+\]", "[]", x) for x in re.findall(r"Mapping memory (\\\S+) in module", log)))}
    shutil.copy(one(f"{d}/06-*/reports/stat.rpt"), o); shutil.copy(one(f"{d}/06-*/reports/chk.rpt"), o)
    if "MACROS" in r and t.startswith("npu"): shutil.copy(f"{d}/resolved.json", o)
    if split:
        p = subprocess.run([sys.executable, f"{HERE}/area_split.py", d, f"{o}/area_split.json"], capture_output=True, text=True, check=True)
        open(f"{o}/area_split.txt", "w").write(p.stdout); s["split"] = json.load(open(f"{o}/area_split.json"))
        assert s["split"]["ff_total"] == s["ff"] and abs(s["split"]["area_total"] - s["std_area"] - sum(b["sram_area"] for b in s["split"]["blocks"].values())) < 1
    if sta:
        p = json.load(open(f"{d}/prelayout/prelayout_sta.json"))
        assert not any(p["rc"].values()) and len(p["ws"]["buffered"]) == 3 and all(p["cat"]["buffered"][SS].values()), t
        s["cat"] = p["cat"]["buffered"][SS]; s["kinds"] = p["kinds"]; s["ws"] = p["ws"]; s["drv"] = p["drv"]
        w = {}
        g = lambda n: re.sub(r"\[\d+\]", "[]", n)
        for sl, a, b in p["ends"]:
            k = ("SRAM" if "u_macro" in a else g(a), "SRAM" if "u_macro" in b else g(b))
            if k not in w or sl < w[k]: w[k] = sl
        with open(f"{o}/worst_by_register.csv", "w") as f:
            f.write("slack_ns,start_register,end_register\n" + "".join(f"{v:.3f},{a},{b}\n" for (a, b), v in sorted(w.items(), key=lambda x: x[1])))
        os.makedirs(f"{o}/paths", exist_ok=True)
        for n in p["kinds"]: shutil.copy(f"{d}/prelayout/{n}.rpt", f"{o}/paths")
        q = dict(p); q.pop("ends"); json.dump(q, open(f"{o}/prelayout_sta.json", "w"), indent=1)
    S[t] = s; return s


N = run("npu"); P = run("pp"); N2 = run("npu_area2"); P2 = run("pp_area2")
run("lane", sta=False)
for t in ("part_big", "part_small", "part_rest", "part_big_area2", "part_small_area2", "part_big_nobooth", "part_small_nobooth", "part_big_nobooth_area2", "part_small_nobooth_area2"): run(t, False, False)
for t in ("npu", "pp", "npu_area2", "pp_area2"):
    assert S[t]["latch"] == S[t]["unmapped"] == S[t]["check_errors"] == 0 and S[t]["sram"] == (6 if t.startswith("npu") else 0), t
mm = lambda a: f"{a / 1e6:.4f}"
B, B2 = N["split"]["blocks"], N2["split"]["blocks"]; L, L2 = N["split"]["lane_parts"], N2["split"]["lane_parts"]
print("\n== blocks"); RTL = {"u_array": (7084, 6956), "u_buf": (1035, 995), "u_ctrl": (534, 534), "u_dma": (433, 430), "u_pp": (3597, 3597), "u_regs": (345, 329), "top": (1, 1)}
for b in ("u_pp", "u_array", "u_buf", "u_ctrl", "u_dma", "u_regs", "top"):
    print(f"| `{b}` | {mm(B[b]['area'])} | {100 * B[b]['area'] / N['std_area']:.1f}% | {B[b]['cells']} | {mm(B2[b]['area'])} | {RTL[b][0]} | {RTL[b][1]} | {B[b]['ff']} | {B[b]['ff'] - RTL[b][1]:+d} |")
sram = B["u_buf"]["sram_area"]
print("std", mm(N["std_area"]), "sram", mm(sram), "total", mm(N["std_area"] + sram), "| area2 std", mm(N2["std_area"]), "ff", N["ff"], N2["ff"])
print("\n== post-processing (inside npu_top | alone | alone, AREA 2)"); LP, LP2 = P["split"]["lane_parts"], P2["split"]["lane_parts"]
for k in ("mul_big", "mul_small", "rest", "outside_lanes"):
    print(f"| {k} | {mm(LP[k]['area'])} | {100 * LP[k]['area'] / P['std_area']:.1f}% | {LP[k]['area'] / 8:.0f} | {LP[k]['ff']} | {mm(LP2[k]['area'])} | {mm(L[k]['area'])} |")
print("total", mm(P["std_area"]), mm(P2["std_area"]), mm(B["u_pp"]["area"]), "ff", P["ff"])
print("\n== parts");
for t in S:
    if t.startswith(("part", "lane")): print(t, S[t]["strategy"], S[t]["booth"], round(S[t]["std_area"], 1), S[t]["ff"])
print("\n== timing (npu | pp alone | npu AREA 2)")
for n, v in N["cat"].items():
    q = P["cat"].get(n); q2 = N2["cat"].get(n)
    print(f"| {n} | {N['kinds'].get(n, '-')} | {v['slack']:+.2f} | {q and format(q['slack'], '+.2f')} | {q2['slack']:+.2f} | `{v['start']}` → `{v['end']}` |")
print(N["ws"], N["drv"], "\n", P["ws"], P["drv"], "\n", N2["ws"])
print("\n== die"); H = 20
for t, A in (("AREA 3", N["std_area"]), ("AREA 2", N2["std_area"])):
    for name, grow, util in (("spec rule 1.48 / 0.73", 1.48, .73), ("n8_r3 measured 0.721 / 0.559, 0.709", 0.721 / 0.559, .709)):
        std = A * grow / util; mac = 6 * (784.48 + 2 * H) * (336.46 + 2 * H); side = math.sqrt(std + mac) + 72
        print(f"{t} {name}: std {std / 1e6:.2f} + macros with {H} um halo {mac / 1e6:.2f} mm2 -> side {side:.0f} um, {side * side / 1e6:.2f} mm2")
S["memories"] = N["memories_mapped"]
for t in S:
    if isinstance(S[t], dict) and "split" in S[t]: S[t]["split"] = {k: S[t]["split"][k] for k in ("blocks", "lane_parts", "sram_total", "ff_total", "ff_types")}
json.dump(S, open(f"{out}/summary.json", "w"), indent=1); print(S["memories"])
