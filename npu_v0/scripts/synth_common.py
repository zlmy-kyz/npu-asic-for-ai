"""Shared by synth1_tables.py and synth2_tables.py: collects the evidence of one synthesis
run into the report folder. Stops if a run, an STA corner or a check is missing: nothing is
made from partial data. The script that imports it is called with <flow/runs> <report folder>."""
import glob, gzip, json, math, os, re, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
SS = "nom_ss_1p08v_125c"
runs, out = map(os.path.abspath, sys.argv[1:3]); os.makedirs(out, exist_ok=True)
one = lambda p: glob.glob(p)[0]
area = lambda t: float(re.search(r"Chip area for module .*?: ([\d.]+)", open(one(f"{runs}/{t}/06-*/reports/stat.rpt")).read()).group(1))
S = {}
mm = lambda a: f"{a / 1e6:.4f}"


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



def lanes(s):
    """number of post-processing lanes in a netlist"""
    return sum(bool(re.fullmatch(r"lane\d+", k)) for k in s["split"]["lane_parts"])


def die(name, A, H=20):
    """edge of the chip from the standard-cell area: rule of the array spec, and as measured on n8_r3"""
    for rule, grow, util in (("spec rule 1.48 / 0.73", 1.48, .73), ("n8_r3 measured 0.721 / 0.559, 0.709", 0.721 / 0.559, .709)):
        std = A * grow / util; mac = 6 * (784.48 + 2 * H) * (336.46 + 2 * H); side = math.sqrt(std + mac) + 72
        print(f"{name} {rule}: std {std / 1e6:.2f} + macros with {H} um halo {mac / 1e6:.2f} mm2 -> side {side:.0f} um, {side * side / 1e6:.2f} mm2")


def save():
    for t in S:
        if isinstance(S[t], dict) and "split" in S[t]: S[t]["split"] = {k: S[t]["split"][k] for k in ("blocks", "lane_parts", "sram_total", "ff_total", "ff_types")}
    json.dump(S, open(f"{out}/summary.json", "w"), indent=1)
