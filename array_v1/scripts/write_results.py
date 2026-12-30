#!/usr/bin/env python3
"""Fill the {{...}} fields of a RESULTS template from reports/<run>/ (no number typed by hand).
usage: write_results.py <run> <template.md> <out.md>      stops if a field has no value"""
import glob, json, os, re, subprocess, sys
A = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); run, tpl, out = sys.argv[1:]; d = f"{A}/reports/{run}"
J = lambda f: json.load(open(f"{d}/{f}")); v = J("verdict.json"); m = J("metrics.json"); C = J("sta_signoff.json")["corners"]
assert v["signoff_clean"], v["fail_reasons"]
tab = subprocess.run([sys.executable, A + "/scripts/results_tables.py", run], capture_output=True, text=True, check=True).stdout
blocks = [b for b in tab.split("\n\n") if b.startswith("| ")]
w = lambda k, f=min: f(C, key=lambda c: C[c][k]); s, h, sk = w("setup_ws"), w("hold_ws"), w("skew", max)
short = lambda c: "_".join(c.split("_")[:2])
def path(c, k):
    t = open(f"{d}/sta/{c}/{k}_worst.rpt").read(); a, b = (re.search(rf"^{x}: (\S+)", t, re.M)[1] for x in ("Startpoint", "Endpoint"))
    nl = open(glob.glob(f"{A}/flow/runs/{run}/final/nl/*.nl.v")[0]).read()
    q = lambda i: re.search(re.escape(i) + r"\s*\(.*?\.Q\(\s*\\?(.*?)\s*\)", nl, re.S)[1]
    i = t.index("(DFFQX1)"); n = len(re.findall(r"/Y \((?!BUF)", t[i:t.index("data arrival time")])); n2 = len(re.findall(r"/Y \(BUF", t[i:t.index("data arrival time")]))
    return f"`{q(a)}` → `{q(b)}`，{n} 级逻辑门加 {n2} 个缓冲器，`reports/{run}/sta/{c}/{k}_worst.rpt`"
x = "design__instance__%s__class:timing_repair_buffer"; area = m["design__instance__area__stdcell"]
dens = re.findall(r"^(\S+)\s+Density % =\s+([\d.]+)%\s+\[(.*?)\]", open(f"{d}/density.txt").read(), re.M)
assert len(dens) >= 9, dens
def gls(n):
    t = open(f"{A}/reports/gls/{n}.log").read(); return re.findall(r"PASS=(\d+) FAIL=(\d+)", t)[-1], re.search(r"wall=(\d+)s", t)[1], re.search(r"netlist sha256 (\w{8})", t)[1]
def lec(n): return re.search(r"Of those cells (\d+) are proven and (\d+) are unproven", open(f"{A}/reports/formal/cut_{n}.log").read()).groups()
src = J("sources.json")["nl_sha256"]; g1, g2, ga, gm = gls(run + "_final_a03_a04_a07"), gls(run + "_final_a10"), gls("n3_syn_a01"), gls(run + "_neg_gate")
assert g1[2] == g2[2] == src[:8] and g1[0] == ("3", "0") and g2[0] == ("1", "0") and ga[0] == ("1", "0") and gm[0][1] != "0"
ls, lf, ns, nf = lec("n8_r2_syn"), lec(run + "_final"), lec("n8_r2_neg_syn"), lec(run + "_neg_gate")
assert ls[1] == lf[1] == "0" and ns[1] != "0" and nf[1] != "0"
clk = open(f"{A}/reports/formal/cut_{run}_neg_clock.pair.txt").read(); assert "clock is inverted" in clk
psha = lambda n: re.search(r"netlist sha256 (\w+)", open(f"{A}/reports/formal/cut_{n}.pair.txt").read())[1]
import hashlib; syn = hashlib.sha256(open(glob.glob(f"{A}/flow/runs/{run}/*-synthesis/pe_array.nl.v")[0], "rb").read()).hexdigest()
assert psha(run + "_final") == src and psha("n8_r2_syn") == syn
func = f"""| 检查 | 结果 |
| --- | --- |
| 形式等价，综合网表 | {ls[0]} 个点全部证明相等，6956 个触发器全部配对 |
| 形式等价，最终网表 | {lf[0]} 个点全部证明相等，6956 个触发器全部配对 |
| 反例 | 综合网表改错一个门：{ns[1]} 个点证不出；最终网表改错一个门：{nf[1]} 个点证不出；一个触发器的时钟反相：配对检查报错 |
| 门级仿真，最终网表 | A3、A4、A7 通过（{int(g1[1]) // 60} 分钟），A10 前 100 块通过（{int(g2[1]) // 60} 分钟）；改错一个门的网表 {gm[0][1]} 个用例全部报错 |
| 门级仿真，A1 | 通过，用同样设置综合的 N = 3 网表 |

门级仿真用 EZ130 自带的 Verilog 模型，没有反标延迟。"""
T = {}
for f in glob.glob(f"{A}/flow/runs/{run}/[0-9]*/runtime.txt"):
    a = open(f).read().split(":"); T[os.path.basename(os.path.dirname(f))] = int(a[0]) * 3600 + int(a[1]) * 60 + float(a[2])
mg = sum(t for n, t in T.items() if n.endswith("magic-drc")); al = sum(T.values()); dr = sum(t for n, t in T.items() if "detailedrouting" in n)
open(f"{d}/step_times.txt", "w").write("".join(f"{n} {t:.0f} s\n" for n, t in sorted(T.items(), key=lambda q: int(q[0].split("-")[0]))))
tm = f"所有步骤一共 {al / 60:.0f} 分钟，其中 Magic DRC {mg / 60:.0f} 分钟（不计入 3 小时），其余 {(al - mg) / 60:.0f} 分钟，里面详细布线 {dr / 60:.0f} 分钟。每一步的用时在 `reports/{run}/step_times.txt`。第 1～47 步的用时是第 2 次的。填充、KLayout 各套规则、LVS 和签核 STA 在流程外另跑，和 Magic DRC 同时进行。"
F = {"NITEMS": len(v["items"]), "SETUP": f"{C[s]['setup_ws']:+.3f}", "SETUPC": short(s), "HOLD": f"{C[h]['hold_ws']:+.3f}", "HOLDC": short(h), "SKEW": f"{C[sk]['skew']:.3f}", "SKEWC": short(sk),
     "UTIL": f"{100 * m['design__instance__utilization']:.1f}%", "FMAX": "、".join(f"{short(c)} {1000 / (10 - C[c]['setup_ws']):.1f} MHz" for c in C if "_ss_" in c), "ITEMS": blocks[0], "CORNERS": blocks[1].strip(),
     "RECORDS": "，".join(f"{a} {b:.6g}" for a, b in v["records"].items()), "SETUPPATH": path(s, "setup"), "HOLDPATH": path(h, "hold"),
     "AREA": f"| 项 | 数 |\n| --- | --- |\n| 布局后单元面积 | {area / 1e6:.3f} mm² |\n| 利用率 | {100 * m['design__instance__utilization']:.1f}% |\n| 修时序的缓冲器（含修 slew、cap 和 hold） | {m[x % 'count']} 个，{m[x % 'area'] / 1e6:.3f} mm²，占单元面积 {100 * m[x % 'area'] / area:.1f}% |\n| 时钟缓冲器 | {m['design__instance__count__class:clock_buffer']} 个 |\n| 天线二极管 | {m['design__instance__count__class:antenna_cell']} 个 |\n| 线长 | {m['route__wirelength'] / 1e6:.3f} m |",
     "DENSITY": "| 层 | 密度 | 规则 |\n| --- | --- | --- |\n" + "\n".join(f"| {a} | {b}% | {re.sub(' +', ' ', c)} |" for a, b, c in dens if a != "LBE"), "FUNC": func, "TIME": tm}
t = open(tpl).read()
for k, x in F.items(): t = t.replace("{{%s}}" % k, str(x))
assert "{{" not in t, re.findall(r"{{.*?}}", t); open(out, "w").write(t); print("wrote", out)
