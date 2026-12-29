"""One row per synthesis strategy of spec v1.2 step 1 (flow/synth_explore.sh).

usage: explore_summary.py <flow/runs> <reports/synth8>   (host or container)
Reads runs/syn8_<name> (stat.rpt, latch.rpt, netlist, resolved.json,
prelayout/prelayout_sta.json), runs adder_depth.py on every netlist, writes
summary.json and summary.csv and copies the small evidence files. Stops if a
strategy is missing or its STA did not finish: no row is made from partial data.
"""
import csv, glob, hashlib, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from latch_cells import latch_cells  # noqa: E402
NAMES = ["default", "area_0", "area_1", "area_2", "area_3", "delay_0", "delay_1", "delay_2", "delay_3", "delay_4", "ref_area3"]
SS = "nom_ss_1p08v_125c"
runs, out = sys.argv[1:3]
rows = []
for n in NAMES:
    d = f"{runs}/syn8_{n}"; one = lambda p: glob.glob(f"{d}/{p}")[0]
    r = json.load(open(f"{d}/resolved.json")); rpt = open(one("06-*/reports/stat.rpt")).read()
    nl = one("06-*/pe_array.nl.v"); txt = open(nl).read()
    p = json.load(open(f"{d}/prelayout/prelayout_sta.json"))
    assert p["rc"] == 0 and len(p["ws"]["buffered"]) == 3 and len(p["ws"]["raw"]) == 3, n
    m = json.load(open(one("*-openroad-staprepnr/state_out.json")))["metrics"]
    log = open(one("06-*/ez130-synthesis.log")).read()
    skipped = "generic abc pass skipped" in log
    assert skipped == (not r["SYNTH_GENERIC_ABC"]) == (n != "ref_area3"), n
    ad = subprocess.run([sys.executable, f"{HERE}/adder_depth.py", nl], capture_output=True, text=True)
    assert ad.returncode in (0, 1), ad.stdout
    b = p["cat"]["buffered"][SS]; reg = {k: v["slack"] for k, v in b.items() if k not in ("from_input", "outport")}
    w = min(reg, key=reg.get)
    rows.append({"name": n, "strategy": r["SYNTH_STRATEGY"], "generic_abc": r["SYNTH_GENERIC_ABC"],
        "area_um2": round(float(re.search(r"Chip area for module .*?: ([\d.]+)", rpt).group(1)), 1),
        "cells": int(re.search(r"^\s+(\d+)\s+\S+\s+cells$", rpt, re.M).group(1)),
        "ff": len(re.findall(r"^\s*DFF\w+\s", txt, re.M)), "ff_types": sorted(set(re.findall(r"^\s*(DFF\w+)\s", txt, re.M))),
        "latch": latch_cells(nl), "unmapped": m["design__instance_unmapped__count"], "check_errors": m["synthesis__check_error__count"],
        "mult": round(b["mult"]["slack"], 3), "acc": round(b["acc"]["slack"], 3), "mult_acc": round(min(b["mult"]["slack"], b["acc"]["slack"]), 3), "reg2reg": round(reg[w], 3), "reg2reg_class": w,
        "from_input": round(b["from_input"]["slack"], 3), "from_input_start": b["from_input"]["start"],
        "area_buffered_um2": round(p["buffered_area"] * 1e12, 1), "drv_buffered": p["drv"]["buffered"][SS],
        "adder": ad.stdout.splitlines()[-1].split("-> ")[-1], "adder_growth": float(re.search(r"([\d.]+) gates per bit", ad.stdout).group(1)),
        "adder_depth": int(re.search(r" 31:(\d+)", ad.stdout).group(1)), "netlist_sha256": hashlib.sha256(open(nl, "rb").read()).hexdigest()})
    e = f"{out}/{n}"; os.makedirs(e, exist_ok=True)
    for f in (one("06-*/reports/stat.rpt"), f"{d}/prelayout/prelayout_sta.json", f"{d}/prelayout/buffered.{SS}.max.rpt", f"{d}/resolved.json"): shutil.copy(f, e)
    open(f"{e}/adder_depth.txt", "w").write(ad.stdout)
json.dump(rows, open(f"{out}/summary.json", "w"), indent=1)
with open(f"{out}/summary.csv", "w", newline="") as f:
    c = csv.DictWriter(f, rows[0].keys(), lineterminator="\n"); c.writeheader(); c.writerows(rows)
for r in rows: print(r["name"], r["area_um2"], r["ff"], r["mult"], r["acc"], r["reg2reg"], r["reg2reg_class"], r["from_input"], r["cells"], r["adder"], r["adder_growth"])
