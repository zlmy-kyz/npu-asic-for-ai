"""Estimate before detailed routing against the extracted wires: setup, hold, clock spread, slew, cap, in 9 conditions, as Markdown.
usage: est_vs_real.py EST_DIR STAGE_SUMMARY.json SIGNOFF_STA_DIR OUT.md [OUT.json]
EST_DIR: <cond>.slack and <cond>.slew of dump_pins.tcl; SIGNOFF_STA_DIR: <corner>/pins.slack, pins.slew and sta_signoff.json.
Hold and slew are compared at the same end point and the same pin: the worst of the one list looked up in the other, and the
difference over all of them. Pins that are in one list only (cells added after the estimate) are counted, not hidden."""
import json, re, statistics as st, sys
est, stage, real, out = sys.argv[1:5]; E = json.load(open(stage)); R = json.load(open(real + "/sta_signoff.json"))["corners"]
K = {"1": "nom", "0.85": "min", "1.16": "max"}; V = {"ss": "ss_1p08v_125c", "tt": "tt_1p20v_25c", "ff": "ff_1p32v_m40c"}; CO = {"ss": "慢", "tt": "典型", "ff": "快"}
def slack(f): return {p[0]: (float(p[1]), float(p[2])) for p in (l.split() for l in open(f)) if len(p) == 3 and "INF" not in "".join(p).upper()}
def slew(f): return {m[1].replace("\\", ""): float(m[2]) for m in re.finditer(r"^(\S+)\s+-?[\d.]+\s+(-?[\d.]+)\s+-?[\d.]+ \(VIOLATED\)", open(f).read(), re.M)}
LIM = {"ss": 0.5952, "tt": 0.476, "ff": 0.38}
T, H, S, J = [], [], [], {}
for c in CO:
    for k in K:
        q, r = f"{c}_x{k}", next(x for x in R if x.startswith(K[k]) and V[c][:2] in x.split("_")); n = f"{CO[c]} × {k}"; e0, r0 = E[q], R[r]
        a, b = slack(f"{est}/{q}.slack"), slack(f"{real}/{r}/pins.slack"); same = a.keys() & b.keys(); u, v = slew(f"{est}/{q}.slew"), slew(f"{real}/{r}/pins.slew"); ps = u.keys() & v.keys()
        assert len(same) > 10000 and len(ps) > 100000, (q, len(same), len(ps))
        T.append(f"| {n} | {e0['setup']:+.3f} → {r0['setup_ws']:+.3f} | {r0['setup_ws'] - e0['setup']:+.3f} | {e0['hold']:+.3f} → {r0['hold_ws']:+.3f} | {r0['hold_ws'] - e0['hold']:+.3f} | {e0['spread']:.3f} → {r0['skew']:.3f} | {len(e0['slew'])} → {r0['slew_vio']} | {len(e0['cap'])} → {r0['cap_vio']} |")
        w = min(same, key=lambda p: b[p][0]); d = sorted(b[p][0] - a[p][0] for p in same); z = sorted(b[p][1] - a[p][1] for p in same)
        H.append(f"| {n} | `{w}` | {a[w][0]:+.3f} | {b[w][0]:+.3f} | {b[w][0] - a[w][0]:+.3f} | {d[0]:+.3f} / {st.median(d):+.3f} / {d[-1]:+.3f} | {z[0]:+.3f} / {st.median(z):+.3f} / {z[-1]:+.3f} |")
        over = lambda p, x: x[p] / (LIM[c] if "u_macro/" in p else 1.0); m = max((p for p in ps if "CLK" not in p), key=lambda p: over(p, v)); f = sorted(v[p] - u[p] for p in ps); sr = [p for p in ps if "u_macro/" in p and "CLK" not in p and v[p] > 0]
        S.append(f"| {n} | `{m}` | {u[m]:.3f} | {v[m]:.3f} | {over(m, v) * 100:.0f}% | {f[int(len(f) * .001)]:+.3f} / {st.median(f):+.3f} / {f[int(len(f) * .999)]:+.3f} | {max((over(p, v) for p in sr), default=0) * 100:.0f}% |")
        J[q] = {"corner": r, "endpoints": len(same), "endpoints_only_in_one": len(a.keys() ^ b.keys()), "pins": len(ps), "pins_only_in_one": len(u.keys() ^ v.keys()), "hold_diff": [d[0], st.median(d), d[-1]], "setup_diff": [z[0], st.median(z), z[-1]], "hold_worst": [w, *a[w][:1], *b[w][:1]], "slew_worst": [m, u[m], v[m]]}
o = ["每格是“布线前估的 → 提取后算的”，差是后减前。× 0.85、× 1、× 1.16 分别对 min、nom、max 寄生。\n", "| 条件 | setup | 差 | hold | 差 | 到达差 | slew 超限 | cap 超限 |", "| --- | --- | --- | --- | --- | --- | --- | --- |", *T,
     "\n**hold，同一个端点比**（提取后最差的那个端点；后两列是全部端点的最小 / 中位 / 最大差）\n", "| 条件 | 端点 | 估的 | 提取后 | 差 | hold 差 | setup 差 |", "| --- | --- | --- | --- | --- | --- | --- |", *H,
     "\n**slew，同一个脚比**（提取后离上限最近的那个脚；差是全部脚的 0.1% / 中位 / 99.9%）\n", "| 条件 | 脚 | 估的 | 提取后 | 占上限 | slew 差 | SRAM 输入脚最高占上限 |", "| --- | --- | --- | --- | --- | --- | --- |", *S,
     f"\n只在一边有的：端点 {max(x['endpoints_only_in_one'] for x in J.values())} 个，脚 {max(x['pins_only_in_one'] for x in J.values())} 个。"]
open(out, "w").write("\n".join(o) + "\n"); len(sys.argv) > 5 and json.dump(J, open(sys.argv[5], "w"), indent=1); print("\n".join(o[:13]))
