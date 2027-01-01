"""Table of the 9 corners without / with fill, then the mixed cases for hold in the fast corner:
launch clock branch and data path as in variant A, capture branch beyond the split point as in variant B."""
import json, re, sys
W, R = sys.argv[1:]
def val(v):
    t = open(f"{W}/sta/{v}.log").read(); return [float(re.search(k + r" (\S+)", t)[1]) for k in ("ws_max", "ws_min", "skew")] + [re.search(r"slew (\d+) cap (\d+)", t).groups()]
duet = json.load(open(R + "/reports/n8_r3/sta_signoff.json"))["corners"]
print("corner              setup            hold             raw skew         slew, cap with fill")
for p in ("min", "nom", "max"):
    for c in ("ss_1p08v_125c", "tt_1p20v_25c", "ff_1p32v_m40c"):
        b, f, d = val(f"base_{p}_{c}"), val(f"fill_{p}_{c}"), duet[f"{p}_{c}"]
        assert max(abs(b[0] - d["setup_ws"]), abs(b[1] - d["hold_ws"]), abs(b[2] - d["skew"])) < 1e-6, "not the delivered result"
        print(f"{p}_{c:15s} " + "  ".join(f"{x:.3f} -> {y:.3f}" for x, y in zip(b[:3], f[:3])) + "  " + ", ".join(f[3]))
def paths(v):
    r = {}
    for c in json.load(open(f"{W}/sta/d_{v}/hold.json"))["checks"]:
        s, t = [[p["pin"] for p in c.get(k, [])] for k in ("source_clock_path", "target_clock_path")]
        if len(s) < 3 or not t or c["endpoint"] in r: continue      # input ports have no launch branch
        k = [a for a, b in zip(s, t) if a == b and a.endswith("/Y")]
        n = next(i for i, (a, b) in enumerate(zip(s + [""], t + ["-"])) if a != b); k = [a for a in s[:n] if a.endswith("/Y")]
        r[c["endpoint"]] = (c["slack"] * 1e9, k[-1], t[-1])
    return r
clk = {v: {l.split()[0]: float(l.split()[1]) for l in open(f"{W}/sta/d_{v}/clk.txt")} for v in ("base_min", "base_max", "fill_min", "fill_max")}
print("\nhold, 0.10 ns uncertainty already taken off, register to register")
for A, B in (("base_min", "fill_min"), ("base_max", "fill_max"), ("base_min", "base_max"), ("base_min", "fill_max")):
    a, b, o = clk[A], clk[B], []
    for e, (slack, split, ck) in paths(A).items():
        sh = 1.05 * ((b[ck] - b[split]) - (a[ck] - a[split])); o.append((slack - max(0, sh), slack, sh, split, e))
    w = min(o); print(f"launch {A}, capture {B}: {len(o)} paths, worst {w[0]:+.4f} (was {w[1]:+.4f}, capture {w[2]:+.4f} later, split at {w[3]}), below zero: {sum(x[0] < 0 for x in o)}")
