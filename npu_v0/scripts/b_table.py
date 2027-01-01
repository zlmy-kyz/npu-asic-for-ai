"""The B table of TASK.md as Markdown, with a verdict per row, from stage_check.py's summary.json (3 conditions x 3 capacitances).
usage: b_table.py <summary.json> [--detours n] [--overflow n] [--copies n] [--power-bad n] [--unrouted n]      exit 1 if a row fails; a missing number fails"""
import argparse, json, sys
a = argparse.ArgumentParser(); a.add_argument("f"); [a.add_argument(x, type=int) for x in ("--detours", "--overflow", "--copies", "--power-bad", "--unrouted")]; a = a.parse_args()
S = json.load(open(a.f)); CO = {"ss": "慢", "tt": "典型", "ff": "快"}; K = ("1", "0.85", "1.16"); bad = []
assert sorted(S) == sorted(f"{c}_x{k}" for c in CO for k in K), sorted(S)
g = lambda d, n: "—" if not d["min"].get(n) else f"{d['min'][n][0]:+.3f}"
print("| 条件 | 电容 | setup | SRAM 读数 | hold 最差 | 进 SRAM | 输入口 | 触发器之间 | 到达差 | 时钟翻转最大 | 数据 slew 超限 | 时钟 slew 超限 | cap 超限 |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
for c in CO:
    for k in K:
        d = S[f"{c}_x{k}"]; print(f"| {CO[c]} | × {k} | {d['setup']:+.3f} | {d['max']['from_sram'][0]:+.3f} | {d['hold']:+.3f} | {g(d, 'into_sram')} | {g(d, 'from_inputs')} | {g(d, 'ff_to_ff')} | {d['spread']:.3f} | {d['clock_slew_max'][0]:.3f} | {len(d['slew'])} | {len(d['clock_slew_over_0.60'])} | {len(d['cap'])} |")
w = lambda q, f, ks=K: f((S[f"{c}_x{k}"][q], f"{CO[c]} × {k}") for c in CO for k in ks)
rows = []
def row(n, v, ok, lim): rows.append((n, v, lim, ok)); ok or bad.append(n)
for ks, lim in ((("1", "0.85"), 0.6), (("1.16",), 0.2)):
    v, x = w("setup", min, ks); row(f"setup，电容 {' 和 '.join('× ' + k for k in ks)}", f"{v:+.3f}（{x}）", v >= lim, f"≥ +{lim}")
for n, q in (("进 SRAM", "into_sram"), ("输入口", "from_inputs"), ("触发器之间", "ff_to_ff"), ("SRAM 出来", "from_sram")):
    v, x = min((S[f"{c}_x{k}"]["min"][q], f"{CO[c]} × {k}") for c in CO for k in K); row(f"hold，{n}", f"{v[0]:+.3f}（{x}）", v[0] >= 0.13, "≥ +0.13")
v, x = w("hold", min); row("hold，全部", f"{v:+.3f}（{x}）", v >= 0.13, "≥ +0.13")
v, x = w("spread", max); row("时钟到达差", f"{v:.3f}（{x}）", v <= 0.40, "≤ 0.40")
n = sum(len(d["slew"]) for d in S.values()); row("slew，数据和 SRAM 的脚", f"{n} 条", n == 0, "0")
n = sum(len(d["clock_slew_over_0.60"]) for d in S.values()); v, x = w("clock_slew_max", max); row("slew，时钟脚", f"{n} 条，最大 {v[0]:.3f}（{x}）", n == 0, "0")
n = sum(len(d["cap"]) for d in S.values()); row("cap", f"{n} 条", n == 0, "0")
row("全局布线溢出，最后一步之后重新数", a.overflow, a.overflow == 0, "0"); row("绕远的线", a.detours, a.detours == 0, "0"); row("走线没接到的脚", a.unrouted, a.unrouted == 0, "0")
n = {d["ffs"] for d in S.values()}; row("触发器", *((lambda z: (z, z == 14598))(n.pop() if len(n) == 1 else None)), "14,598")
n = {(d["macros"], d["sram_clocks"]) for d in S.values()}; row("SRAM", 6 if n == {(6, 6)} else str(n), n == {(6, 6)}, "6")
row("复制的触发器", a.copies, a.copies == 296, "296"); row("没接上电源网的 SRAM 电源脚（共 18 个）", a.power_bad, a.power_bad == 0, "0")
print("\n| 项 | 最差 | 要求 | 判断 |\n| --- | --- | --- | --- |"); [print(f"| {n} | {v} | {l} | {'过' if ok else '**没过**'} |") for n, v, l, ok in rows]
print("\nB", "FAIL: " + ", ".join(bad) if bad else "PASS", file=sys.stderr); sys.exit(bool(bad))
