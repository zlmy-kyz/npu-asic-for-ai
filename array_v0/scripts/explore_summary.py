"""Summarise a SynthesisExploration run of pe_array, one row per SYNTH_STRATEGY.

Reads, per strategy, the LibreLane steps <n>-synthesis-<s> (stat.rpt,
latch.rpt, netlist) and <n>-sta-<s> (state_out.json metrics: raw pre-layout
STA, nom_tt / nom_ss / nom_ff, ideal clock), plus <pl_dir>/<s>/prelayout_sta.json
written by prelayout_sta.py (raw and buffered STA by path class).

usage: explore_summary.py <explore run dir> <pl_dir> [--md]   -> CSV (or markdown) on stdout
"""
import glob, json, os, re, sys
from collections import Counter

EXP_FF = 6956        # ISSUES_array_v0.md item 9, no merging
EXP_FF_MERGED = 6661  # with the equivalent diagonal control FFs merged
SS = "nom_ss_100C_1v60"
COLS = ["strategy", "area_um2", "cells", "ff", "ff_ctrl", "latch_cells", "latch_rpt",
        "raw_ws_tt", "raw_ws_ss", "raw_ws_ff", "raw_tns_ss", "raw_slew_vio_ss", "raw_cap_vio_ss",
        "buf_area_um2", "buf_ws_tt", "buf_ws_ss", "buf_ws_ff",
        "ss_mult", "ss_acc", "ss_sh", "ss_from_ctrl", "ss_from_drain", "ss_from_input", "ss_worst_class", "ss_worst_start"]


def row(rundir, pl, s):
    syn = glob.glob(os.path.join(rundir, f"*-synthesis-{s}"))[0]
    sta = glob.glob(os.path.join(rundir, f"*-sta-{s}"))[0]
    rpt = open(os.path.join(syn, "reports", "stat.rpt")).read()
    area = float(re.search(r"Chip area for module .*?: ([\d.]+)", rpt).group(1))
    cells = int(re.search(r"^\s+(\d+)\s+\S+\s+cells$", rpt, re.M).group(1))
    ff = sum(int(m.group(1)) for m in re.finditer(r"^\s+(\d+)\s+\S+\s+sky130_fd_sc_hd__\w*df\w*$", rpt, re.M))
    lat = sum(int(m.group(1)) for m in re.finditer(r"^\s+(\d+)\s+\S+\s+sky130_fd_sc_hd__\w*dl\w*$", rpt, re.M))
    lr = [l for l in open(os.path.join(syn, "reports", "latch.rpt")).read().splitlines()
          if l.strip() and "Executing PROC_DLATCH" not in l]
    nl = open(glob.glob(os.path.join(syn, "*.nl.v"))[0]).read()
    qs = [m.group(1) for m in re.finditer(r"sky130_fd_sc_hd__\w*df\w*\s+\S+\s*\(.*?\.Q\(([^()]*?)\)", nl, re.S)]
    ctrl = sum(1 for q in qs if re.search(r"\.u_pe\.(en_out|clr_out|last_out|last_q|en_in)\b", q))
    m = json.load(open(os.path.join(sta, "state_out.json")))["metrics"]
    W = lambda c: m[f"timing__setup__ws__corner:{c}"]
    p = json.load(open(os.path.join(pl, s, "prelayout_sta.json")))
    bc = p["cat"]["buffered"][SS]
    data = {k: v for k, v in bc.items() if not k.startswith("from_")}
    wc = min(data, key=lambda k: data[k]["slack"])
    g = lambda k: round(bc[k]["slack"], 3) if k in bc else ""
    return [s.upper().replace("-", " "), round(area, 1), cells, ff, ctrl, lat, "; ".join(lr) or "none",
            round(W("nom_tt_025C_1v80"), 3), round(W(SS), 3), round(W("nom_ff_n40C_1v95"), 3),
            round(m[f"timing__setup__tns__corner:{SS}"], 1),
            m.get(f"design__max_slew_violation__count__corner:{SS}"),
            m.get(f"design__max_cap_violation__count__corner:{SS}"),
            round(p["buffered_area"] * 1e12, 1),
            round(p["ws"]["buffered"]["nom_tt_025C_1v80"], 3), round(p["ws"]["buffered"][SS], 3),
            round(p["ws"]["buffered"]["nom_ff_n40C_1v95"], 3),
            g("mult"), g("acc"), g("sh"), g("from_ctrl"), g("from_drain"), g("from_input"), wc, data[wc]["start"]]


def main():
    rundir, pl = sys.argv[1:3]
    md = "--md" in sys.argv
    rows = [row(rundir, pl, s) for s in
            ["default", "area-0", "area-1", "area-2", "area-3", "delay-0", "delay-1", "delay-2", "delay-3", "delay-4"]]
    if md:
        print("| " + " | ".join(COLS) + " |"); print("|" + " --- |" * len(COLS))
        for r in rows: print("| " + " | ".join(str(x) for x in r) + " |")
    else:
        print(",".join(COLS))
        for r in rows: print(",".join(f'"{x}"' if isinstance(x, str) and "," in x else str(x) for x in r))
    print(f"# expected FF: {EXP_FF} (no merge) / {EXP_FF_MERGED} (diagonal control FFs merged)", file=sys.stderr)


if __name__ == "__main__":
    main()
