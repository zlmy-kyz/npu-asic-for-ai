#!/usr/bin/env python3
"""Transition time of every clock pin of a delivered layout in all 9 corners against 0.60 ns (flow/clock_slew.tcl).
usage (container): clock_slew.py <gds folder with *.nl.v.gz, *.{min,nom,max}.spef.gz, *.signoff.sdc.gz> <out.json> [--addcap <net> <pF>]
--addcap: counter-example, a grounded capacitor on one clock net, in every SPEF."""
import concurrent.futures as cf, glob, gzip, json, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); D, OUT = sys.argv[1:3]; T = tempfile.mkdtemp(); LIMIT = 0.60
C9 = [f"{p}_{c}" for p in ("min", "nom", "max") for c in ("ss_1p08v_125c", "tt_1p20v_25c", "ff_1p32v_m40c")]
def put(src, dst, f=lambda t: t):
    t = (gzip.open(src, "rt") if src.endswith(".gz") else open(src)).read(); open(dst, "w").write(f(t)); return dst
def addcap(t):
    net, pf = sys.argv[4], float(sys.argv[5]); i = re.search(r"^(\*\d+) " + re.escape(net) + "$", t, re.M)[1]
    m = re.search(r"^\*D_NET " + re.escape(i) + r" .*?^\*END$", t, re.M | re.S); b = m[0]
    k, n, v = re.findall(r"^(\d+) (\S+) ([\d.eE+-]+)$", b[b.index("*CAP"):b.index("*RES")], re.M)[-1]
    return t[:m.start()] + b.replace(f"{k} {n} {v}", f"{k} {n} {float(v) + pf:.6f}", 1) + t[m.end():]
add = addcap if "--addcap" in sys.argv else (lambda t: t)
nl = put([f for f in glob.glob(D + "/*.nl.v.gz") if "synth" not in f][0], T + "/nl.v"); sdc = put(glob.glob(D + "/*.signoff.sdc.gz")[0], T + "/signoff.sdc")
sp = {p: put(glob.glob(f"{D}/*.{p}.spef.gz")[0], f"{T}/{p}.spef", add) for p in ("min", "nom", "max")}
def one(c):
    p, lib = c.split("_", 1); o = f"{T}/{c}"
    env = dict(os.environ, LIB=f"/foss/pdks/ihp-sg13g2/libs.ref/ez130_8t/lib/ez130_8t_{lib}.lib.gz", NL=nl, SPEF=sp[p], SDC=sdc, OUT=o)
    q = subprocess.run(["/foss/tools/openroad-librelane/bin/sta", "-no_splash", "-no_init", "-exit", HERE + "/../flow/clock_slew.tcl"], env=env, capture_output=True, text=True)
    assert "VAL done 1" in q.stdout, q.stdout[-1500:] + q.stderr[-500:]
    v = dict(re.findall(r"^VAL (\S+) (\S+)", q.stdout, re.M))
    al = {m[1]: float(m[3]) for m in re.finditer(r"^(\S+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+-?[\d.]+ \(VIOLATED\)", open(o + ".slew").read(), re.M)}
    pins = [l.split() for l in open(o + ".pins")]; need = [a for a, d, n in pins if n != "0"]; miss = [n for n in need if n not in al]
    assert not miss and len(need) > 1000, (c, len(need), miss[:5])
    s = sorted(((al[n], n) for n in need), reverse=True)
    return c, {"pins": len(need), "ff_clock_pins": sum(n.endswith("/CK") for n in need), "port": al["clk"], "worst": s[0], "over_0.60": [x for x in s if x[0] > LIMIT], "tool_slew_vio": int(v["tool_slew_vio"]), "tool_slew_vio_with_clock_path_0.10": int(v["tool_slew_vio_clock_path_0.10"])}
with cf.ThreadPoolExecutor(2) as ex: R = dict(ex.map(one, C9))
json.dump({"folder": D, "args": sys.argv[3:], "limit": LIMIT, "corners": R}, open(OUT, "w"), indent=1)
for c, r in R.items(): print(c, r["pins"], "clock pins,", r["ff_clock_pins"], "flip-flops, port", r["port"], "worst", *r["worst"], "| over 0.60:", len(r["over_0.60"]), "| the tool's own count", r["tool_slew_vio"], "and with clock_path 0.10:", r["tool_slew_vio_with_clock_path_0.10"])
