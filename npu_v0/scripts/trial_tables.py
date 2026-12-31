"""Collects the evidence of the step 2 trial into the report folder and prints the tables of trial1.md.
Stops if a stage, a corner or a run is missing.
usage (container): trial_tables.py <run[:last step][,continued run]> <prelayout dir> <sta dir of trial_sta.py> <report folder>
The report folder gets one subfolder per try, named by the last run without its _p<n> ending."""
import glob, json, os, re, shutil, sys
last = {os.path.abspath(x.split(":")[0]): int((x + ":999").split(":")[1]) for x in sys.argv[1].split(",")}; runs = list(last); run = runs[-1]; pre, sta, out = map(os.path.abspath, sys.argv[2:5]); tag = re.sub(r"_p\d+$", "", os.path.basename(run)); o = f"{out}/{tag}"; os.makedirs(o, exist_ok=True)
P = json.load(open(f"{pre}/prelayout_sta.json")); PC = P["cat"]["buffered"]["nom_ss_1p08v_125c"]
cl = open(f"{pre}/classes.tcl").read()
S = {"tag": tag, "stages": {}}


def parse(d):
    t = open(f"{d}/run.log").read(); assert "VAL done 1" in t, d
    r = {"val": dict(re.findall(r"^VAL (\S+) (\S+)", t, re.M)), "cat": {}, "reads": [], "mslew": [], "cells": {}, "dlen": {}, "macros": {}}
    for k, n, rest in re.findall(r"^CAT (\S+) (\S+) (.*)", t, re.M):
        w = rest.split(); r["cat"][f"{k}.{n}"] = None if w[0] == "none" else {"slack": float(w[0]), "start": w[1], "end": w[2]}
    r["reads"] = [(float(a), b, c) for a, b, c in re.findall(r"^READ (\S+) (\S+) (\S+)", t, re.M)]
    r["mslew"] = [(float(a), b) for a, b in re.findall(r"^MSLEW (\S+) (\S+)", t, re.M)]
    r["cells"] = {a: (int(b), float(c)) for a, b, c in re.findall(r"^CELLS (\S+) (\d+) (\S+)", t, re.M)}
    r["dlen"] = {(a.replace("\\", ""), b.replace("\\", "")): (float(c), int(d)) for a, b, c, d in re.findall(r"^DLEN (\S+) (\S+) (\S+) (\d+)", t, re.M)}
    r["macros"] = {a.replace("\\", ""): b.split() for a, b in re.findall(r"^MACRO (\S+) (.*)", t, re.M)}
    r["send"] = re.findall(r"^SEND (\S+) (\S+) (\S+)", t, re.M); r["hend"] = re.findall(r"^HEND (\S+) (\S+) (\S+)", t, re.M)
    c = [l.split() for l in open(f"{d}/clock_arrival.rpt")]; r["clk"] = {n.replace("\\", ""): float(a) for a, n in c}
    return r


def path(f):
    """numbers of one full_clock_expanded report"""
    t = open(f).read(); L = t.splitlines(); v = {}
    num = lambda s: [float(x) for x in re.findall(r"(?<![\w.\]])-?\d+\.\d+", s)]
    seen = False
    for l in L:
        if "slack" in l: v["slack"] = num(l)[0]
        elif "data arrival time" in l and "arrival" not in v: v["arrival"] = num(l)[0]; seen = True
        elif "library setup time" in l: v["setup"] = num(l)[0]
        elif "clock reconvergence pessimism" in l: v["crpr"] = num(l)[0]
        elif re.search(r"/(CK|A_CLK) \(", l) and "launch" not in v: v["launch"] = num(l.split(" ^ ")[0].split(" v ")[0])[-1]; first = l
        elif re.search(r"/(CK|A_CLK) \(", l) or re.search(r"\^ \S+/CK\b", l): v["capture"] = num(l.split(" ^ ")[0])[-1]
        elif re.search(r"/A_DOUT\S* \(", l): v["dout"] = num(re.split(r" [v^] ", l)[0])[-1]
    a = next(i for i, l in enumerate(L) if re.search(r"/(CK|A_CLK) \(", l)); b = next(i for i, l in enumerate(L) if "data arrival time" in l)
    v["gates"] = sum(bool(re.search(r"/(Y|S|CO|YC|YS)\S* \(", l)) for l in L[a:b])  # data path only, without the clock tree
    v["data"] = v["arrival"] - v["launch"] if "launch" in v else None
    return v


for st in ("cts", "postcts", "final"):
    for c in ("ss", "tt", "ff"): S["stages"][f"{st}_{c}"] = parse(f"{sta}/{st}_{c}")
G = S["stages"]; F = G["final_ss"]; f2 = lambda x: "-" if x is None else f"{x:+.2f}"
print("== setup by class, slow corner: before layout | after CTS | CTS repaired | final | worst path of final")
rows = sorted(P["kinds"], key=lambda n: F["cat"][f"setup.{n}"]["slack"])
g = lambda s, n: G[s]["cat"].get(f"setup.{n}")
for n in rows: print(f"| {n} | {P['kinds'][n]} | {PC[n]['slack']:+.2f} | {g('cts_ss', n)['slack']:+.2f} | {g('postcts_ss', n)['slack']:+.2f} | **{g('final_ss', n)['slack']:+.2f}** |")
for n in ("reg2reg", "from_input", "to_output"): print(f"| {n} | - | {PC[n]['slack']:+.2f} | {g('cts_ss', n)['slack']:+.2f} | {g('postcts_ss', n)['slack']:+.2f} | **{g('final_ss', n)['slack']:+.2f}** |")
print("\n== stage | corner | setup | hold | slew | cap | wires | FF clock first / last / spread | A_CLK of the macros")
for k, r in G.items():
    ff = [v for n, v in r["clk"].items() if n.endswith("/CK")]; mc = {n: v for n, v in r["clk"].items() if n.endswith("A_CLK")}
    v = r["val"]; r["ffclk"] = (min(ff), max(ff), len(ff)); r["mclk"] = mc
    print(f"| {k} | {float(v['setup_ws']):+.3f} | {float(v['hold_ws']):+.3f} | {v['slew_vio']} | {v['cap_vio']} | {v['wires']} | {min(ff):.3f} / {max(ff):.3f} / {max(ff) - min(ff):.3f} ({len(ff)}) | {' '.join(f'{x:.3f}' for x in mc.values())} |")
print("\n== same path: class | data delay before layout | final | ratio | slack before | final | same start and end pins")
for n in [x for x in ("pp_mul_m1", "pp_mul_x1", "pp_add_bias", "pp_mul3_round", "pp_round2_e4", "pp_short_r9", "ctrl", "array_acc", "array_mult", "sram_out") if x in P["kinds"] and (x != "ctrl" or "pp_mul3_round" in P["kinds"])]:
    a = path(f"{pre}/{n}.rpt"); b = path(f"{sta}/final_ss/setup.same_{n}.rpt"); w = path(f"{sta}/final_ss/setup.{n}.rpt"); m = path(f"{sta}/cts_ss/setup.same_{n}.rpt")
    print(f"| {n} | {a['data']:.2f} | cts {m['data']:.2f} | {b['data']:.2f} | {b['data'] / a['data']:.2f} | {a['slack']:+.2f} | {b['slack']:+.2f} | worst of class: {w['data']:.2f} ({w['data'] / a['data']:.2f}x), {w['slack']:+.2f}, gates {a['gates']} -> {b['gates']} |")
    S.setdefault("same", {})[n] = {"pre": a, "cts": m, "final": b, "worst": w}
print("\n== SRAM reads: macro | slack | DOUT delay | wire to D | A_CLK | CK | setup | crpr | worst pin, length um, nets")
for m in sorted(G["final_ss"]["macros"]):
    k = m.replace(".", "_").replace("[", "").replace("]", ""); q = path(f"{sta}/final_ss/read.{k}.rpt")
    w = min(x for x in F["reads"] if x[1].replace("\\", "").startswith(m)); pin = w[1].replace("\\", "").rsplit("/", 1)[1]
    ls = [v for (a, b), v in F["dlen"].items() if a == m]; ln = F["dlen"].get((m, pin))
    ck = F["clk"][m + "/A_CLK"]; fc = F["clk"][w[2].replace("\\", "").rsplit("/", 1)[0] + "/CK"]
    sl = [x[0] for x in F["reads"] if x[1].replace("\\", "").startswith(m)]
    S.setdefault("reads", {})[m] = {**q, "pin": pin, "len": ln, "aclk": ck, "ck": fc, "slack_best": max(sl), "n": len(sl), "len_max": max(ls)[0], "place": F["macros"][m]}
    print(f"| {m} | {w[0]:+.3f} (best {max(sl):+.3f}, {len(sl)}) | {q['dout'] - q['launch']:.3f} | {q['arrival'] - q['dout']:.3f} | {ck:.3f} | {fc:.3f} | {fc - ck:+.3f} | {q['setup']:.3f} | {q['crpr']:.3f} | {pin} {ln} max {max(ls)} |")
print("\n== hold: stage_corner | worst | into SRAM | out of SRAM | reg2reg")
for k, r in G.items(): print(f"| {k} |", " | ".join(f2((r["cat"].get(x) or {}).get("slack")) for x in ("hold.reg2reg", "hold.sram_in", "hold.sram_out_any", "hold.from_input", "hold.to_output")), "|")
print("\n== cells: kind | count | mm2, final"); [print(f"| {a} | {n} | {x / 1e6:.4f} |") for a, (n, x) in sorted(F["cells"].items(), key=lambda q: -q[1][1])]
for k in G: print(k, "worst slew on an SRAM input pin", max(G[k]["mslew"]), "pins over 0.5952 (library slew):", sum(x[0] > .5952 for x in G[k]["mslew"]), "of", len(G[k]["mslew"]))
print("\n== steps"); tot = 0
for d in [f for x in runs for f in sorted(glob.glob(f"{x}/[0-9]*")) if int(os.path.basename(f).split("-")[0]) <= last[x]]:
    if not os.path.exists(f"{d}/runtime.txt"): continue
    h, m, s = open(f"{d}/runtime.txt").read().strip().split(":"); x = int(h) * 3600 + int(m) * 60 + float(s); tot += x
    ps = glob.glob(f"{d}/*.process_stats.json"); mem = json.load(open(ps[0]))["peak_resources"]["memory_rss"] if ps else "-"
    S.setdefault("steps", []).append((os.path.basename(d), round(x), mem))
with open(f"{o}/step_times.txt", "w") as f:
    for a, b, c in S["steps"]: f.write(f"{a} {b} s, peak {c}\n")
for a, b, c in sorted(S["steps"], key=lambda q: -q[1])[:14]: print(f"| {a} | {b} s | {c} |")
print("sum", round(tot / 60, 1), "min")
ml = [tuple(map(int, l.split(","))) for f in sorted(glob.glob(f"{run}/../../logs/{tag}*.mem.csv")) for l in open(f) if l.count(",") == 2]
print("memory: largest openroad", max(x[2] for x in ml) / 1048576, "GiB, all processes", max(x[1] for x in ml) / 1048576, "GiB"); S["mem_gib"] = [max(x[2] for x in ml) / 1048576, max(x[1] for x in ml) / 1048576]
# evidence
shutil.copy(f"{run}/resolved.json", o); shutil.copy(f"{pre}/prelayout_sta.json", o + "/prelayout_sta.json"); shutil.rmtree(f"{o}/sta", ignore_errors=True)
def skip(d, n):
    c = os.path.basename(d); return [x for x in n if x == "run.tcl" or x in ("cts_tt", "cts_ff", "postcts_tt", "postcts_ff") or (os.path.abspath(d) == sta and os.path.isfile(f"{d}/{x}")) or x == "run.log" or (x == "clock_arrival.rpt" and c.split("_")[0] != "final")]
shutil.copytree(sta, f"{o}/sta", ignore=skip)  # fast and typical corners before the final stage are only in summary.json
q = json.load(open(f"{o}/prelayout_sta.json")); q.pop("ends", None); json.dump(q, open(f"{o}/prelayout_sta.json", "w"), indent=1)
for k in G:
    r = G[k]; r.pop("clk"); r["dlen"] = {f"{a}/{b}": v for (a, b), v in r["dlen"].items()}; r["setup_below_1.5ns"] = len(r.pop("send")); r["hold_below_0.1ns"] = len(r.pop("hend")); r["reads"] = len(r["reads"]); r["mslew"] = max(r["mslew"])
json.dump(S, open(f"{o}/summary.json", "w"), indent=1)
