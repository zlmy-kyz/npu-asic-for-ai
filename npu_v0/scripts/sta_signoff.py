#!/usr/bin/env python3
"""Sign-off STA of npu_top in all 9 corners, independent of LibreLane's own STA step
(flow/sta_signoff.tcl, one OpenSTA process per corner). From array_v1/scripts/sta_signoff.py.

usage (in the container):
  sta_signoff.py RUN_DIR OUT_DIR [--nl F] [--sdc F] [--spef-dir D] [--extra F.tcl] [--corners a,b] [--sram-lib corner=slow|typ|fast|none] [--par n]
RUN_DIR is a LibreLane run (final/nl, final/spef/<min|nom|max>, resolved SDC).
The options replace one input; the counter-examples use them.
Writes OUT_DIR/<corner>/*.rpt and OUT_DIR/sta_signoff.json. Everything that is missing leaves "complete" false; the judge
treats that as failed.

Tied SRAM pins: each macro has 208 inputs that the RTL ties to a constant (self test, A_DLY, A_BM). They are looked up in
the netlist and have to hang on a tie cell of the right value. Only then they are taken out of "no clock" and
"unconstrained"; one wrong pin makes the count tied_wrong, which fails on its own.
"""
import argparse, concurrent.futures as cf, glob, hashlib, json, os, re, subprocess, sys

P = "/foss/pdks/ihp-sg13g2/libs.ref"; M = "RM_IHPSG13_1P_1024x64_c2_bm_bist"
LIB = P + "/ez130_8t/lib/ez130_8t_%s.lib.gz"; MLIB = P + "/sg13g2_sram/lib/" + M + "_%s.lib.gz"
SRAM = {"ss_1p08v_125c": "slow_1p08V_125C", "tt_1p20v_25c": "typ_1p20V_25C", "ff_1p32v_m40c": "fast_1p32V_m55C"}
STA = "/foss/tools/openroad-librelane/bin/sta"; HERE = os.path.dirname(os.path.abspath(__file__)); CLOCK_SLEW = 0.60
C9 = [f"{p}_{c}" for p in ("min", "nom", "max") for c in SRAM]
SECT = {"unconstrained": r"There (?:is|are) (\d+) unconstrained endpoints?", "no_clock": r"There (?:is|are) (\d+) unclocked register/latch pins?",
        "no_input_delay": r"There (?:is|are) (\d+) input ports? missing set_input_delay", "loops": r"There (?:is|are) (\d+) combinational loops?",
        "multiple_clock": r"There (?:is|are) (\d+) register/latch pins? with multiple clocks"}
TIED = {"A_BIST_CLK": (None, 0), "A_BIST_EN": (None, 0), "A_BIST_MEN": (None, 0), "A_BIST_WEN": (None, 0), "A_BIST_REN": (None, 0),
        "A_BIST_ADDR": (10, 0), "A_BIST_DIN": (64, 0), "A_BIST_BM": (64, 0), "A_DLY": (None, 1), "A_BM": (64, 1)}


def netlist(nl):
    """SRAM macros of the netlist and their tied pins: {"srams": n, "dff": n, "tied_ok": [names], "tied_wrong": [...]}"""
    t = open(nl).read(); tie = {}; mac = {}; dff = 0
    for m in re.finditer(r"^\s*([A-Z][A-Za-z0-9_]*)\s+(\\\S+ |[A-Za-z_][\w$]*)\s*\((.*?)\);", t, re.M | re.S):
        c, n, b = m[1], m[2].strip().replace("\\", ""), m[3]
        if c.startswith("DFF"): dff += 1
        elif c in ("TIEHI", "TIELO"):
            q = re.search(r"\.Y\s*\(\s*(\S+?)\s*\)", b)
            if q: tie[q[1].replace("\\", "")] = int(c == "TIEHI")
        elif c == M: mac[n] = b
    ok = []; bad = []
    for n, b in mac.items():
        for p, (w, v) in TIED.items():
            x = re.search(r"\." + p + r"\s*\(\s*(\{.*?\}|[^()]*?)\s*\)", b, re.S); nets = []
            if x: nets = [y.strip().replace("\\", "") for y in x[1].strip("{}").split(",")][::-1]
            names = [p] if w is None else [f"{p}[{i}]" for i in range(w)]
            if len(nets) != len(names): bad.append(f"{n}/{p}: {len(nets)} nets"); continue
            for q, y in zip(names, nets):
                val = tie.get(y, {"1'b0": 0, "1'b1": 1}.get(y)); (ok if val == v else bad).append(f"{n}/{q}" + ("" if val == v else f" on {y}"))
    return {"srams": len(mac), "dff": dff, "tied_ok": ok, "tied_wrong": bad}


def sect_list(t, pat):
    """names listed under one check_setup heading"""
    L = t.splitlines()
    for i, l in enumerate(L):
        if re.search(pat, l):
            r = []
            for x in L[i + 1:]:
                if not x.startswith("  "): break
                r.append(x.strip().replace("\\", ""))
            return r
    return []


def one(spefdir, nl, sdc, extra, out, c, ml, tied):
    p, lib = c.split("_", 1); o = os.path.join(out, c)
    sp = glob.glob(os.path.join(spefdir, p, "*.spef")) or glob.glob(os.path.join(spefdir, p + "_*", "*.spef"))
    r = {"complete": False}
    if len(sp) != 1: r["error"] = f"{len(sp)} SPEF files for {p}"; return c, r
    env = dict(os.environ, CORNER=c, LIB=LIB % lib, MLIB=MLIB % ml if ml else "", NL=nl, SPEF=sp[0], SDC=sdc, OUT=out, EXTRA=extra or "")
    q = subprocess.run([STA, "-no_splash", "-no_init", "-exit", HERE + "/../flow/sta_signoff.tcl"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    os.makedirs(o, exist_ok=True); open(o + "/sta.log", "w").write(q.stdout)
    v = {}
    for l in q.stdout.splitlines():
        w = l.split()
        if w[:1] == ["VAL"]: v[w[1]] = w[2:] if len(w) > 3 else w[2]
        elif w[:1] == ["SRAM"]: r.setdefault("sram_lib", {})[w[1].replace("\\", "")] = [w[2], int(w[3])]
        elif w[:1] == ["MACRO"]: r.setdefault("macro", {}).setdefault(w[1].replace("\\", ""), {})[f"{w[2]}_{w[3]}"] = None if w[4] == "none" else float(w[4])
    want = f"{M}_{SRAM[lib]}/"; r["sram_lib_ok"] = sum(x[0].startswith(want) and x[1] > 0 for x in r.get("sram_lib", {}).values())
    for k in ("setup_ws", "hold_ws", "skew"):
        if k in v: r[k] = float(v[k])
    for k in ("slew_vio", "cap_vio", "pulse_vio", "period_vio", "clock_pins", "ffs", "no_arrival", "unannotated_real", "unannotated_idle", "srams"):
        if k in v: r[k] = int(v[k])
    for k in ("clk_first", "clk_last"):
        if k in v: r[k] = {"time": float(v[k][0]), "pin": v[k][1]}
    if v.get("done") != "1" or q.returncode: return c, r
    t = open(o + "/unconstrained.rpt").read()
    for k, pat in SECT.items():
        m = re.search(pat, t); r[k] = int(m[1]) if m else 0
    for k in ("unconstrained", "no_clock"):       # the tied pins are not counted, by name, and only those the netlist proves
        L = sect_list(t, SECT[k]); r[k + "_tied"] = sum(x in tied for x in L)
        if len(L) != r[k]: r["error"] = f"{k}: {r[k]} counted, {len(L)} listed"; return c, r
        r[k + "_list"] = [x for x in L if x not in tied][:50]; r[k] -= r[k + "_tied"]
    u = open(o + "/unannotated.rpt").read()
    m = re.search(r"Found (\d+) unannotated drivers", u); m2 = re.search(r"Found (\d+) partially unannotated drivers", u)
    r["unannotated_drivers"] = int(m[1]) if m else None
    r["partially_unannotated_drivers"] = int(m2[1]) if m2 else None
    r["check_setup_other"] = [l for l in t.splitlines() if l.startswith("Warning") and not any(re.search(x, l) for x in SECT.values())]
    # clock pins one by one against 0.60 ns
    al = {m[1]: float(m[3]) for m in re.finditer(r"^(\S+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+-?[\d.]+ \(VIOLATED\)", open(o + "/all_slew.tmp").read(), re.M)}; os.replace(o + "/all_slew.tmp", o + "/pins.slew") if "DUMP" in os.environ else os.remove(o + "/all_slew.tmp")
    need = [x[0] for x in (l.split() for l in open(o + "/clock_net_pins.txt")) if x[2] != "0"]; miss = [n for n in need if n not in al]
    s = sorted(((al[n], n) for n in need if n in al), reverse=True); r["clock_net_pins"] = len(need); r["clock_net_pins_without_slew"] = len(miss); r["clock_slew_list"] = miss[:20]
    with open(o + "/clock_slew.rpt", "w") as h:
        h.write(f"# transition time (ns) of every pin of the clock network, limit {CLOCK_SLEW}\n# corner {c}\n# netlist {nl}\n# spef {sp[0]}\n"); h.writelines(f"{a:.4f} {n}\n" for a, n in s)
    if s: r["clock_slew_worst"] = list(s[0]); r["clock_slew_vio"] = sum(a > CLOCK_SLEW for a, _ in s)
    r["complete"] = r["unannotated_drivers"] is not None and not miss and all(k in r for k in ("setup_ws", "hold_ws", "skew", "slew_vio", "cap_vio", "pulse_vio", "period_vio", "clock_pins", "clock_slew_vio", "unannotated_real", "srams")) and r["unannotated_real"] + r["unannotated_idle"] == r["unannotated_drivers"]
    return c, r


def main():
    a = argparse.ArgumentParser(); a.add_argument("run"); a.add_argument("out")
    for o in ("--nl", "--sdc", "--spef-dir", "--extra", "--corners"): a.add_argument(o)
    a.add_argument("--sram-lib", action="append", default=[]); a.add_argument("--par", type=int, default=3)
    a = a.parse_args(); f = os.path.join(a.run, "final")
    nl = a.nl or glob.glob(f + "/nl/*.nl.v")[0]
    sdc = a.sdc or sorted(glob.glob(a.run + "/*-openroad-stapostpnr/nom_tt_1p20v_25c/resolved.sdc"))[-1]
    sd = a.spef_dir or f + "/spef"; out = os.path.abspath(a.out); os.makedirs(out, exist_ok=True)
    cs = a.corners.split(",") if a.corners else C9; ml = {c: SRAM[c.split("_", 1)[1]] for c in cs}
    for x in a.sram_lib:
        c, k = x.split("="); ml[c] = None if k == "none" else next(y for y in SRAM.values() if y.startswith(k))
    N = netlist(nl); tied = set(N["tied_ok"])
    with cf.ThreadPoolExecutor(a.par) as ex:
        res = dict(ex.map(lambda c: one(sd, os.path.abspath(nl), os.path.abspath(sdc), a.extra and os.path.abspath(a.extra), out, c, ml[c], tied), cs))
    sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
    N["tied_ok"] = len(tied)
    d = {"netlist": nl, "netlist_sha256": sha(nl), "sdc": sdc, "sdc_sha256": sha(sdc), "extra": a.extra, "sram_lib_changed": a.sram_lib, "in_netlist": N, "corners": res}
    json.dump(d, open(out + "/sta_signoff.json", "w"), indent=1)
    print("netlist:", N["srams"], "SRAM macros,", N["dff"], "flip-flops, tied pins", N["tied_ok"], "right,", len(N["tied_wrong"]), "wrong", N["tied_wrong"][:3])
    for c, r in res.items():
        print(c, {k: r.get(k) for k in ("complete", "setup_ws", "hold_ws", "skew", "clock_pins", "no_arrival", "slew_vio", "clock_slew_vio", "clock_slew_worst", "cap_vio", "pulse_vio", "period_vio", "sram_lib_ok", "unconstrained", "unconstrained_tied", "no_clock", "no_clock_tied", "unannotated_drivers", "unannotated_real", "check_setup_other", "error") if k in r})
    sys.exit(0 if all(r["complete"] for r in res.values()) else 2)


if __name__ == "__main__":
    main()
