#!/usr/bin/env python3
"""Sign-off STA of a finished run in all 9 corners, independent of LibreLane's
own STA step (flow/sta_signoff.tcl, one OpenSTA process per corner).

usage (in the container):
  sta_signoff.py RUN_DIR OUT_DIR [--nl F] [--sdc F] [--spef-dir D] [--extra F.tcl] [--corners a,b]
RUN_DIR is a LibreLane run (final/nl, final/spef/<min|nom|max>, resolved SDC).
The options replace one input; the counter-examples use them.
Writes OUT_DIR/<corner>/*.rpt and OUT_DIR/sta_signoff.json:
  per corner: setup_ws, hold_ws, slew_vio, cap_vio, unconstrained
  (count from check_setup), unannotated (list), skew, first / last clock pin.
A corner whose process did not reach its end mark is written with complete
false; judge.py treats that as failed.
"""
import argparse, concurrent.futures as cf, glob, hashlib, json, os, re, subprocess, sys

PDK = "/foss/pdks/ihp-sg13g2/libs.ref/ez130_8t/lib/ez130_8t_%s.lib.gz"
STA = "/foss/tools/openroad-librelane/bin/sta"
HERE = os.path.dirname(os.path.abspath(__file__))
C9 = [f"{p}_{c}" for p in ("min", "nom", "max") for c in ("ss_1p08v_125c", "tt_1p20v_25c", "ff_1p32v_m40c")]
SECT = {"unconstrained": r"There (?:is|are) (\d+) unconstrained endpoints?", "no_clock": r"There (?:is|are) (\d+) unclocked register/latch pins?",
        "no_input_delay": r"There (?:is|are) (\d+) input ports? missing set_input_delay", "loops": r"There (?:is|are) (\d+) combinational loops?",
        "multiple_clock": r"There (?:is|are) (\d+) register/latch pins? with multiple clocks"}


def one(run, spefdir, nl, sdc, extra, out, c):
    p, lib = c.split("_", 1)
    sp = glob.glob(os.path.join(spefdir, p, "*.spef")) or glob.glob(os.path.join(spefdir, p + "_*", "*.spef"))
    r = {"complete": False}
    if len(sp) != 1: r["error"] = f"{len(sp)} SPEF files for {p}"; return c, r
    env = dict(os.environ, CORNER=c, LIB=PDK % lib, NL=nl, SPEF=sp[0], SDC=sdc, OUT=out, EXTRA=extra or "")
    q = subprocess.run([STA, "-no_splash", "-no_init", "-exit", HERE + "/../flow/sta_signoff.tcl"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    os.makedirs(os.path.join(out, c), exist_ok=True)
    open(os.path.join(out, c, "sta.log"), "w").write(q.stdout)
    v = {}
    for l in q.stdout.splitlines():
        w = l.split()
        if w[:1] == ["VAL"]: v[w[1]] = w[2:] if len(w) > 3 else w[2]
    for k in ("setup_ws", "hold_ws", "skew"):
        if k in v: r[k] = float(v[k])
    for k in ("slew_vio", "cap_vio", "ffs", "ffs_no_arrival", "unannotated_real", "unannotated_idle"):
        if k in v: r[k] = int(v[k])
    for k in ("clk_first", "clk_last"):
        if k in v: r[k] = {"time": float(v[k][0]), "pin": v[k][1]}
    if v.get("done") == "1" and q.returncode == 0:
        t = open(os.path.join(out, c, "unconstrained.rpt")).read()
        for k, pat in SECT.items():
            m = re.search(pat, t); r[k] = int(m[1]) if m else 0
        u = open(os.path.join(out, c, "unannotated.rpt")).read()
        m = re.search(r"Found (\d+) unannotated drivers", u); m2 = re.search(r"Found (\d+) partially unannotated drivers", u)
        r["unannotated_drivers"] = int(m[1]) if m else None
        r["partially_unannotated_drivers"] = int(m2[1]) if m2 else None
        r["unannotated_list"] = [l.strip() for l in u.splitlines() if re.match(r"\s+\S+$", l)]
        # check_setup must say something we understand; an unknown warning is not a zero
        r["check_setup_other"] = [l for l in t.splitlines() if l.startswith("Warning") and not any(re.search(x, l) for x in SECT.values())]
        r["complete"] = r["unannotated_drivers"] is not None and all(k in r for k in ("setup_ws", "hold_ws", "skew", "slew_vio", "cap_vio", "ffs", "unannotated_real")) and r["unannotated_real"] + r["unannotated_idle"] == r["unannotated_drivers"]
    return c, r


def main():
    a = argparse.ArgumentParser(); a.add_argument("run"); a.add_argument("out")
    for o in ("--nl", "--sdc", "--spef-dir", "--extra", "--corners"): a.add_argument(o)
    a = a.parse_args(); f = os.path.join(a.run, "final")
    nl = a.nl or glob.glob(f + "/nl/*.nl.v")[0]
    sdc = a.sdc or sorted(glob.glob(a.run + "/*-openroad-stapostpnr/nom_tt_1p20v_25c/resolved.sdc"))[-1]
    sd = a.spef_dir or f + "/spef"; out = os.path.abspath(a.out); os.makedirs(out, exist_ok=True)
    cs = a.corners.split(",") if a.corners else C9
    with cf.ThreadPoolExecutor(3) as ex:
        res = dict(ex.map(lambda c: one(a.run, sd, os.path.abspath(nl), os.path.abspath(sdc), a.extra and os.path.abspath(a.extra), out, c), cs))
    sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
    d = {"netlist": nl, "netlist_sha256": sha(nl), "sdc": sdc, "sdc_sha256": sha(sdc), "extra": a.extra, "corners": res}
    json.dump(d, open(out + "/sta_signoff.json", "w"), indent=1)
    for c, r in res.items():
        print(c, {k: r.get(k) for k in ("complete", "setup_ws", "hold_ws", "skew", "slew_vio", "cap_vio", "unconstrained", "no_clock", "unannotated_drivers", "unannotated_real", "check_setup_other", "error") if k in r})
    sys.exit(0 if all(r["complete"] for r in res.values()) else 2)


if __name__ == "__main__":
    main()
