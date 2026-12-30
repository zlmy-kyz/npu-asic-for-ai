#!/usr/bin/env python3
"""Data tables of RESULTS_array_v1.md from reports/<run>/, so that no number in
them is typed by hand. usage: results_tables.py <run>      -> markdown on stdout
Sections: verdict, 9 corners, clock, paths, area, density."""
import json, os, re, sys
A = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); d = f"{A}/reports/{sys.argv[1]}"; J = lambda f: json.load(open(f"{d}/{f}"))
num = lambda x: "无数据" if x is None else (f"{x:.3f}" if isinstance(x, float) else str(x))
C = J("sta_signoff.json")["corners"]; v = J("verdict.json"); m = J("metrics.json")
print("判决：", "SIGNOFF CLEAN" if v["signoff_clean"] else "没过：" + "、".join(v["fail_reasons"])); print("\n| 类 | 项 | 结果 | 上限 | 过没过 |\n| --- | --- | --- | --- | --- |")
for i in v["items"]: print(f"| {i['class']} | {i['item']} | {num(i['value'])} | {i['limit']} | {'过' if i['pass'] else '**没过**'} |")
print("\n| corner | setup 最差（ns） | hold 最差（ns） | 时钟最早 / 最晚到达（ns） | 原始 skew（ns） | slew | cap |\n| --- | --- | --- | --- | --- | --- | --- |")
for c, r in C.items():
    t = open(f"{d}/sta/{c}/clock_arrival.rpt").read(); lo, hi = (float(re.search(rf"# {k} ([\d.]+)", t)[1]) for k in ("earliest", "latest"))
    assert abs(hi - lo - r["skew"]) < 1e-5
    print(f"| {c} | {r['setup_ws']:+.3f} | {r['hold_ws']:+.3f} | {lo:.3f} / {hi:.3f} | {r['skew']:.3f} | {r['slew_vio']} | {r['cap_vio']} |")
s = min(C, key=lambda c: C[c]["setup_ws"]); h = min(C, key=lambda c: C[c]["hold_ws"])
for c, k in ((s, "setup"), (h, "hold")):
    t = open(f"{d}/sta/{c}/{k}_worst.rpt").read(); g = lambda w: re.search(rf"^{w}: (.*)", t, re.M)[1]
    pre = t[:t.index("data arrival time")]; print(f"\n{k} 最差：{c} {C[c][k + '_ws']:+.4f}，{g('Startpoint')} -> {g('Endpoint')}，数据路径 {len(re.findall(r'/Y ', pre[pre.rfind('/CK') if '/CK' in pre else 0:]))} 级门")
x = "design__instance__%s__class:timing_repair_buffer"; sa = m["design__instance__area__stdcell"]
print(f"\n单元面积 {sa:.0f}，利用率 {m['design__instance__utilization']:.4f}，修时序缓冲器 {m[x % 'count']} 个 {m[x % 'area']:.0f}（{100 * m[x % 'area'] / sa:.1f}%），线长 {m['route__wirelength']}，天线二极管 {m.get('design__instance__count__class:antenna_cell')}，时钟缓冲器 {m.get('design__instance__count__class:clock_buffer')}")
print("外推 fmax（只作参考）：", ", ".join(f"{c} {1000 / (10 - C[c]['setup_ws']):.1f} MHz" for c in C if "_ss_" in c)); print("记录：", v["records"])
