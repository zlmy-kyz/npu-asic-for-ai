#!/usr/bin/env python3
"""Step 0: extract the same routed layout with every OpenRCX rule file of the PDK
and compare (spec v1.1 "提取规则").

usage (in the container): rcx_compare.py RUN_DIR OUT_DIR      -> OUT/rcx_compare.json, .md, spef/<set>/
sets: patterns (IHP_rcx_patterns.rules), nom, min, max (ihp-sg13g2.*.magic.rules), all
as LibreLane extracts (-lef_res: wire and via resistance from the LEF), plus
patterns_r and nom_r with the resistance of the rule file itself, and the
proposed patterns_min / patterns_max (scripts/make_rcx_rules.py).
Per net: total capacitance from the SPEF. Timing: scripts/sta_signoff.py with
that SPEF in the three nom_* corners.
"""
import concurrent.futures as cf, glob, json, os, re, statistics as st, subprocess, sys
import numpy as np
P = "/foss/pdks/ihp-sg13g2"; RX = P + "/libs.tech/librelane/openrcx/"
HERE = os.path.dirname(os.path.abspath(__file__))
SETS = {"patterns": (RX + "IHP_rcx_patterns.rules", "-lef_res"), "nom": (RX + "ihp-sg13g2.nom.magic.rules", "-lef_res"), "min": (RX + "ihp-sg13g2.min.magic.rules", "-lef_res"),
        "max": (RX + "ihp-sg13g2.max.magic.rules", "-lef_res"), "patterns_r": (RX + "IHP_rcx_patterns.rules", ""), "nom_r": (RX + "ihp-sg13g2.nom.magic.rules", ""),
        "patterns_min": (HERE + "/../flow/rcx/patterns_min.rules", "-lef_res"), "patterns_max": (HERE + "/../flow/rcx/patterns_max.rules", "-lef_res")}
LAY = ["Metal2", "Metal3", "Metal4", "Metal5"]


def extract(run, out, s):
    d = f"{out}/spef/{s}/nom"; os.makedirs(d, exist_ok=True); L = P + "/libs.ref/ez130_8t/lef/"
    t = f"{d}/x.tcl"; r, f = SETS[s]
    open(t, "w").write(f"read_lef {L}ez130_sg13g2_tech.lef\nread_lef {L}ez130_8t.lef\nread_def {glob.glob(run+'/final/def/*.def')[0]}\n"
        f"define_process_corner -ext_model_index 0 X\nextract_parasitics -ext_model_file {r} {f}\nwrite_spef {d}/pe_array.spef\nputs RCX_DONE\n")
    q = subprocess.run(["/foss/tools/openroad-librelane/bin/openroad", "-exit", "-no_splash", "-threads", "1", t], capture_output=True, text=True, cwd=d)
    open(d + "/rcx.log", "w").write(q.stdout + q.stderr); assert "RCX_DONE" in q.stdout, q.stdout[-2000:]
    g = [x for x in glob.glob(d + "/*.spef")]
    if g != [d + "/pe_array.spef"]: os.rename(g[0], d + "/pe_array.spef")


def spef(p):
    """net name -> (total C in fF, ground C, coupling C, sum of R in ohm)"""
    t = open(p).read(); cu = {"PF": 1e3, "FF": 1.0}[re.search(r"\*C_UNIT 1(?:\.0*)? (\w+)", t)[1]]; ru = {"OHM": 1.0, "KOHM": 1e3}[re.search(r"\*R_UNIT 1(?:\.0*)? (\w+)", t)[1]]
    nm = dict(re.findall(r"^(\*\d+) (\S+)$", t[t.index("*NAME_MAP"):t.index("*D_NET")], re.M)); out = {}
    for b in t.split("*D_NET ")[1:]:
        h = b.split(None, 2); g = c = r = 0.0; k = None
        for l in b.split("\n")[1:]:
            if l.startswith("*"): k = l.split()[0]; continue
            w = l.split()
            if k == "*CAP": 
                if len(w) == 3: g += float(w[2])
                elif len(w) == 4: c += float(w[3])
            elif k == "*RES" and len(w) == 4: r += float(w[3])
        out[nm[h[0]].replace("\\", "")] = (float(h[1]) * cu, g * cu, c * cu, r * ru)
    return out


def def_lengths(path):
    out, dbu, net, on = {}, 1000, None, False
    for line in open(path):
        if line.startswith("UNITS DISTANCE MICRONS"):
            dbu = int(line.split()[3])
        if line.startswith("NETS "):
            on = True; continue
        if line.startswith("END NETS"):
            break
        if not on:
            continue
        m = re.match(r"\s*- (\S+)", line)
        if m:
            net = m.group(1).replace("\\", ""); out[net] = [0.0] * len(LAY)
        m = re.match(r"\s*(?:\+ ROUTED|NEW) (\w+)(.*)", line)
        if not m or m.group(1) not in LAY or net is None:
            continue
        pts = re.findall(r"\( (\S+) (\S+)(?: \S+)? \)", m.group(2))
        if len(pts) < 2:
            continue
        x0, y0 = int(pts[0][0]), int(pts[0][1])
        for x, y in pts[1:]:
            x1 = x0 if x == "*" else int(x); y1 = y0 if y == "*" else int(y)
            out[net][LAY.index(m.group(1))] += (abs(x1 - x0) + abs(y1 - y0)) / dbu
            x0, y0 = x1, y1
    return out


def main():
    run, out = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]); os.makedirs(out, exist_ok=True)
    with cf.ThreadPoolExecutor(3) as ex: list(ex.map(lambda s: extract(run, out, s), SETS))
    N = {s: spef(f"{out}/spef/{s}/nom/pe_array.spef") for s in SETS}; keys = sorted(set.intersection(*[set(v) for v in N.values()])); assert all(len(v) == len(keys) for v in N.values())
    r = {"nets": len(keys), "total_cap_ff": {s: sum(N[s][k][0] for k in keys) for s in SETS}, "ground_cap_ff": {s: sum(N[s][k][1] for k in keys) for s in SETS},
         "total_res_ohm": {s: sum(N[s][k][3] for k in keys) for s in SETS}}
    big = [k for k in keys if N["patterns"][k][0] > 2.0]; q = sorted(N["nom"][k][0] / N["patterns"][k][0] for k in big)
    r["nom_over_patterns"] = {"nets_over_2ff": len(big), "median": st.median(q), "p5": q[len(q) // 20], "p95": q[-len(q) // 20], "min": q[0], "max": q[-1]}
    for s in ("patterns", "nom"):   # is the typical set between min and max for every net?
        lo = [k for k in keys if N[s][k][0] < N["min"][k][0] - 1e-4]; hi = [k for k in keys if N[s][k][0] > N["max"][k][0] + 1e-4]
        r[f"{s}_outside_min_max"] = {"below_min": len(lo), "above_max": len(hi), "inside": len(keys) - len(lo) - len(hi),
            "worst_below_ff": max((N["min"][k][0] - N[s][k][0] for k in lo), default=0), "worst_above_ff": max((N[s][k][0] - N["max"][k][0] for k in hi), default=0)}
    # capacitance per um per layer
    len_ = def_lengths(glob.glob(run + "/final/def/*.def")[0]); use = [k for k in keys if sum(len_.get(k, [0])) > 20]
    A = np.array([len_[k] for k in use]); r["fit"] = {"nets": len(use), "layers": LAY, "length_um": A.sum(0).tolist(), "pf_per_um": {}}
    for s in SETS:
        b = np.array([N[s][k][0] for k in use]) / 1e3; ok = A.sum(0) > 200; x = np.zeros(len(LAY)); x[ok] = np.linalg.lstsq(A[:, ok], b, rcond=None)[0]
        r["fit"]["pf_per_um"][s] = [float(v) if o else None for v, o in zip(x, ok)]
    r["timing"] = {}
    for s in SETS:
        d = f"{out}/sta/{s}"
        subprocess.run([sys.executable, os.path.dirname(os.path.abspath(__file__)) + "/sta_signoff.py", run, d, "--spef-dir", f"{out}/spef/{s}", "--corners", "nom_ss_1p08v_125c,nom_tt_1p20v_25c,nom_ff_1p32v_m40c"], stdout=subprocess.DEVNULL)
        r["timing"][s] = {c[4:6]: {k: v.get(k) for k in ("setup_ws", "hold_ws", "skew")} for c, v in json.load(open(d + "/sta_signoff.json"))["corners"].items()}
    json.dump(r, open(out + "/rcx_compare.json", "w"), indent=1); print(json.dumps(r, indent=1))
main()
