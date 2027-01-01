"""Timing, clock and electrical checks of one placed or globally routed layout, for the stop before detailed routing.
usage (container): stage_check.py <run with resolved.json> <odb> <sdc> <out dir> [--corners ss,tt,ff] [--kcap 1,0.85,1.16]
                   [--wires placement|global_routing] [--prelayout dir] [--extra file.tcl] [--par n]
Every condition is one OpenROAD process. The clock limit of 0.60 ns is judged here, pin by pin, because the tool does not
apply "set_max_transition -clock_path". Writes <out>/<corner>_x<kcap>.* and <out>/summary.json; stops if something is missing."""
import argparse, collections, json, os, re, subprocess, sys, time
a = argparse.ArgumentParser(); [a.add_argument(x) for x in ("run", "odb", "sdc", "out")]
a.add_argument("--corners", default="ss,tt,ff"); a.add_argument("--kcap", default="1,0.85,1.16"); a.add_argument("--wires", default="global_routing")
a.add_argument("--prelayout"); a.add_argument("--extra", default=""); a.add_argument("--par", type=int, default=4); a = a.parse_args()
HERE = os.path.dirname(os.path.abspath(__file__)); P = "/foss/pdks/ihp-sg13g2/libs.ref"; M = "RM_IHPSG13_1P_1024x64_c2_bm_bist"
COR = {"ss": ("ss_1p08v_125c", "slow_1p08V_125C"), "tt": ("tt_1p20v_25c", "typ_1p20V_25C"), "ff": ("ff_1p32v_m40c", "fast_1p32V_m55C")}
r = json.load(open(f"{a.run}/resolved.json")); os.makedirs(a.out, exist_ok=True); out = os.path.abspath(a.out)
names = []
if a.prelayout: names = list(json.load(open(f"{a.prelayout}/prelayout_sta.json"))["kinds"])
jobs = []
for c in a.corners.split(","):
    for k in a.kcap.split(","):
        o = f"{out}/{c}_x{k}"; lib, ml = COR[c]
        v = {"C": c, "LIB": f"{P}/ez130_8t/lib/ez130_8t_{lib}.lib.gz", "MLIB": f"{P}/sg13g2_sram/lib/{M}_{ml}.lib.gz", "ODB": os.path.abspath(a.odb), "SDC": os.path.abspath(a.sdc),
             "LAYERS": " ".join(f"{l} {x['res']} {x['cap']}" for l, x in r["LAYERS_RC"].get("*", r["LAYERS_RC"].get("nom_*")).items()), "VIAS": " ".join(f"{l} {x['res']}" for l, x in r["VIAS_R"]["*"].items()),
             "KCAP": k, "WIRES": a.wires, "OUT": o, "CLASSES": os.path.abspath(f"{a.prelayout}/classes.tcl") if a.prelayout and c == "ss" else "", "NAMES": " ".join(names), "EXTRA": a.extra and os.path.abspath(a.extra)}
        open(o + ".tcl", "w").write("".join(f"set {x} {{{y}}}\n" for x, y in v.items()) + open(f"{HERE}/stage_check.tcl").read()); jobs.append((c, k, o))
live = []
for c, k, o in jobs:
    while sum(p.poll() is None for p in live) >= a.par: time.sleep(.5)
    live.append(subprocess.Popen(["/foss/tools/openroad-librelane/bin/openroad", "-exit", "-no_init", o + ".tcl"], stdout=open(o + ".log", "w"), stderr=subprocess.STDOUT))
for p in live: p.wait()
num = re.compile(r"^(\S+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+) \(VIOLATED\)")
def table(f): return [(m[1], float(m[2]), float(m[3])) for m in map(num.match, open(f)) if m]
S = {}
for (c, k, o), p in zip(jobs, live):
    t = open(o + ".log").read(); assert p.returncode == 0 and "VAL done 1" in t, o + ".log"
    v = dict(re.findall(r"^VAL (\S+) (\S+)", t, re.M)); d = {"setup": float(v["setup"]), "hold": float(v["hold"]), "ffs": int(v["ffs"]), "sram_clocks": int(v["sram_clocks"]), "macros": int(v["macros"])}
    for q, n, rest in re.findall(r"^CAT (\S+) (\S+) (.*)", t, re.M): w = rest.split(); d.setdefault(q, {})[n] = None if w[0] == "none" else [float(w[0]), *w[1:]]
    ar = [(float(x.split()[0]), x.split()[1]) for x in open(o + ".arrival.txt")]; ar.sort(); ff = [x for x in ar if "u_macro/" not in x[1]]; mc = [x for x in ar if "u_macro/" in x[1]]
    assert len(ff) == d["ffs"] and len(mc) == d["sram_clocks"] and abs(ar[-1][0]) < 1e3
    d.update(spread=ar[-1][0] - ar[0][0], first=ar[0], last=ar[-1], ff_spread=ff[-1][0] - ff[0][0], sram_clock=[mc[0][0], mc[-1][0]])
    slew = table(o + ".slew.rpt"); cap = table(o + ".cap.rpt"); assert len(cap) == int(v["cap"])
    d["slew"] = [x for x in slew]; d["cap"] = cap; d["slew_sram"] = sum("u_macro/" in x[0] for x in slew)
    al = {n: s for n, _, s in table(o + ".allslew.rpt")}; cp = [l.split() for l in open(o + ".clkpins.txt")]
    # an output without a net (dummy load cells) has no transition to check
    need = [x[0] for x in cp if len(x) == 1 or x[2] != "0"]; miss = [n for n in need if n not in al]; assert len(need) > 1000 and not miss, (o, len(need), miss[:5])
    cs = sorted(((al[n], n) for n in need), reverse=True); d["clock_pins"] = len(cs); d["clock_slew_max"] = cs[0]; d["clock_slew_port"] = al["clk"]; d["clock_slew_over_0.60"] = [x for x in cs if x[0] > 0.60]
    d["sram_clock_slew_max"] = max(al[n] for _, n in mc); os.remove(o + ".allslew.rpt"); S[f"{c}_x{k}"] = d
json.dump(S, open(f"{out}/summary.json", "w"), indent=1)
g = lambda d, q, n: "-" if not d[q].get(n) else f"{d[q][n][0]:+.3f}"
print("condition | setup | hold: into SRAM, from inputs, FF to FF, from SRAM | spread FF+SRAM (FF alone) | A_CLK | clock slew: port, worst, pins over 0.60 of all | data slew (SRAM pins) | cap | SRAM read")
for n, d in S.items():
    print(f"{n} | {d['setup']:+.3f} | {d['hold']:+.3f}: {g(d, 'min', 'into_sram')}, {g(d, 'min', 'from_inputs')}, {g(d, 'min', 'ff_to_ff')}, {g(d, 'min', 'from_sram')} | {d['spread']:.3f} ({d['ff_spread']:.3f}) | {d['sram_clock'][0]:.3f}..{d['sram_clock'][1]:.3f}"
          f" | {d['clock_slew_port']:.3f}, {d['clock_slew_max'][0]:.3f} {d['clock_slew_max'][1]}, {len(d['clock_slew_over_0.60'])} of {d['clock_pins']} | {len(d['slew'])} ({d['slew_sram']}) | {len(d['cap'])} | {g(d, 'max', 'from_sram')}")
