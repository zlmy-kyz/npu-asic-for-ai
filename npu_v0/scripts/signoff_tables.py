#!/usr/bin/env python3
"""Tables of part C of reports/signoff1.md and of RESULTS_npu_v0.md from reports/signoff1/<run>/, no number typed by hand.
usage: signoff_tables.py <run> [section...]     sections: verdict corners srams neg time (default: all that have data)"""
import glob, json, os, re, sys
A = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); run = sys.argv[1]; d = f"{A}/reports/signoff1/{run}"; J = lambda f: json.load(open(f"{d}/{f}"))
want = sys.argv[2:] or ["verdict", "corners", "srams", "neg", "time"]; num = lambda x: "无数据" if x is None else (f"{x:.3f}" if isinstance(x, float) else str(x))


def verdict():
    v = J("verdict.json"); print("| # | 类 | 项 | 结果 | 上限 | 过没过 |\n| --- | --- | --- | --- | --- | --- |")
    for n, i in enumerate(v["items"], 1): print(f"| {n} | {i['class']} | {i['item']} | {num(i['value'])} | {i['limit']} | {'过' if i['pass'] else '**没过**'} |")
    print("\n只记录，不计入：" + "，".join(f"{a} {b if b is None else format(b, '.6g')}" for a, b in v["records"].items()) + "。")


def corners():
    C = J("sta_signoff.json")["corners"]; print("| corner | setup 最差 | hold 最差 | 时钟最早 / 最晚到达 | skew | 时钟脚翻转最大 | 数据 slew / 时钟 slew / cap 违例 |\n| --- | --- | --- | --- | --- | --- | --- |")
    for c, r in C.items(): print(f"| {c} | {r['setup_ws']:+.3f} | {r['hold_ws']:+.3f} | {r['clk_first']['time']:.3f} / {r['clk_last']['time']:.3f} | {r['skew']:.3f} | {r['clock_slew_worst'][0]:.3f} | {r['slew_vio']} / {r['clock_slew_vio']} / {r['cap_vio']} |")


def srams():
    C = J("sta_signoff.json")["corners"]; names = sorted({m for r in C.values() for m in r["macro"]}); assert len(names) == 6, names
    print("| SRAM | 读，setup | 读，hold | 写和地址，setup | 写和地址，hold |\n| --- | --- | --- | --- | --- |")
    for m in names:
        def w(k): v, c = min((r["macro"][m][k], c) for c, r in C.items()); return f"{v:+.3f}（{'_'.join(c.split('_')[:2])}）"
        print(f"| `{m.replace('.u_ram.u_macro', '')}` | {w('read_setup')} | {w('read_hold')} | {w('write_setup')} | {w('write_hold')} |")


def neg():
    n = json.load(open(f"{d}/neg.json")); print("| 改坏什么 | 报在哪一项 | 结果 |\n| --- | --- | --- |")
    for k, x in n.items(): print(f"| {x.get('what', k)} | {x.get('item', '')}：{x.get('value', '')} | {'抓到' if x.get('caught') else '**没抓到**'} |")


def time():
    T = []
    for f in glob.glob(f"{A}/flow/runs/{run}/[0-9]*/runtime.txt"):
        a = open(f).read().split(":"); p = os.path.dirname(f); q = glob.glob(p + "/*.process_stats.json")
        mem = max([json.load(open(x)).get("peak_resources", {}).get("memory_rss") or "—" for x in q] or ["—"]); n = os.path.basename(p); T.append((int(n.split("-")[0]), n, int(a[0]) * 3600 + int(a[1]) * 60 + float(a[2]), mem))
    T.sort(); mg = sum(t[2] for t in T if t[1].endswith("magic-drc")); al = sum(t[2] for t in T)
    print("| 步骤 | 用时（分） | 最高内存 |\n| --- | --- | --- |"); rest = 0
    for _, n, s, m in T:
        if s >= 60: print(f"| {n} | {s / 60:.1f} | {m} |")
        else: rest += s
    print(f"| 其余不到 1 分钟的步骤 | {rest / 60:.1f} | — |\n| **一共** | {al / 60:.0f}；其中 Magic DRC {mg / 60:.0f} 不计入上限，计入的是 {(al - mg) / 60:.0f} | — |")


for s in want: globals()[s](); print()
