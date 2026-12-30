#!/usr/bin/env python3
"""Fill the data tables of reports/step0.md from the raw results, so that no
number in them is typed by hand. usage: step0_tables.py TEMPLATE.md OUT.md
Template lines {{VERDICT}}, {{CORNERS}}, {{NEG}}, {{RCX}}, {{FIT}} and, for
the spec v1.2 redo, {{VERDICT_V12}}, {{CORNERS_V12}}, {{HOLD}} are replaced."""
import glob, json, os, re, sys
A = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); P = A + "/reports/n2"; J = lambda f: json.load(open(f))
TOOL = {"setup 最差": "OpenSTA（`scripts/sta_signoff.py`）", "Magic DRC": "Magic，填充前的版图", "布线 DRC": "OpenROAD 详细布线", "非法重叠": "Magic 提取", "两份 GDS 的 XOR": "KLayout",
        "天线（布线工具）": "OpenROAD", "电源网断开（LibreLane）": "OpenROAD，布局前", "电源网断开（最终版图）": "OpenROAD（`checks/power_grid.sh`）", "关键脚悬空": "LibreLane odbpy",
        "latch": "Verilator + 数网表", "lint 警告和错误（含没有驱动的线）": "Verilator", "没映射的单元": "Yosys", "综合检查错误": "Yosys", "LVS": "Magic 提取 + netgen（`checks/lvs.sh`），填充后",
        "填充前后除填充层外的差别": "KLayout（`checks/fill_diff.py`）", "没跑到的 KLayout 规则": "`checks/rule_coverage.py`", "LibreLane 退出码": "LibreLane"}
def tool(i):
    if i["item"] in TOOL: return TOOL[i["item"]]
    if i["class"] in ("时序", "时钟", "电气"): return TOOL["setup 最差"]
    return "KLayout（`checks/klayout_deck.py`），填充后"
num = lambda x: "无数据" if x is None else (f"{x:.3f}" if isinstance(x, float) else str(x))
def verdict():
    o = ["| 类 | 项 | 工具 | N = 2 结果 | 上限 | 过没过 |", "| --- | --- | --- | --- | --- | --- |"]
    for i in J(P + "/verdict.json")["items"]: o.append(f"| {i['class']} | {i['item']} | {tool(i)} | {num(i['value'])} | {i['limit']} | {'过' if i['pass'] else '**没过**'} |")
    return o
def corners(d="n2"):
    o = ["| corner | setup 最差（ns） | hold 最差（ns） | 原始 skew（ns） | max slew | max cap |", "| --- | --- | --- | --- | --- | --- |"]
    return o + [f"| {c} | {r['setup_ws']:+.3f} | {r['hold_ws']:+.3f} | {r['skew']:.3f} | {r['slew_vio']} | {r['cap_vio']} |" for c, r in J(A + f"/reports/{d}/sta_signoff.json")["corners"].items()]
def neg():
    o = ["| 反例 | 弄坏了什么 | 判决里该报的项：正常 → 弄坏后 | 报没报 |", "| --- | --- | --- | --- |"]
    for f in sorted([f for f in glob.glob(A + "/reports/neg/*/result.json") if "/unc_" not in f]):
        r = J(f); ch = "；".join(x for x in r["changed"] if not x.startswith("指标：")).replace("|", "\\|")
        o.append(f"| [`{r['case']}`](neg/{r['case']}/) | {ch} | " + "；".join(f"{w}：{num(x['clean'])} → {num(x['broken'])}" for w, x in r["values"].items()) + f" | {'报了' if r['caught'] else '**没报**'} |")
    return o
def rcx():
    r = J(A + "/reports/rcx/rcx_compare.json"); b = r["total_cap_ff"]["patterns"]
    o = ["| 规则 | 总电容（pF） | 是 patterns 的几倍 | 其中线间耦合（pF） | setup 最差，慢（ns） | hold 最差，快（ns） |", "| --- | --- | --- | --- | --- | --- |"]
    for s, n in (("patterns", "`IHP_rcx_patterns.rules`"), ("nom", "`ihp-sg13g2.nom.magic.rules`"), ("min", "`ihp-sg13g2.min.magic.rules`"), ("max", "`ihp-sg13g2.max.magic.rules`"), ("patterns_min", "建议的 min：patterns × 0.87"), ("patterns_max", "建议的 max：patterns × 1.11")):
        t = r["timing"][s]; c = r["total_cap_ff"][s]; o.append(f"| {n} | {c/1e3:.2f} | {c/b:.2f} | {(c-r['ground_cap_ff'][s])/1e3:.2f} | {t['ss']['setup_ws']:+.3f} | {t['ff']['hold_ws']:+.3f} |")
    return o
def fit():
    r = J(A + "/reports/rcx/rcx_compare.json")["fit"]; spec = [.000189, .000188, .000190, .000165]
    o = ["| 层 | 布线长度（mm） | 规格表（fF/µm） | 建议的 min / nom / max | magic 的 min / nom / max |", "| --- | --- | --- | --- | --- |"]
    for k, l in enumerate(r["layers"]):
        g = lambda *s: " / ".join(f"{r['pf_per_um'][x][k]*1e3:.3f}" for x in s)
        o.append(f"| {l} | {r['length_um'][k]/1e3:.1f} | {spec[k]*1e3:.3f} | {g('patterns_min','patterns','patterns_max')} | {g('min','nom','max')} |")
    return o
def verdict_cmp():
    """v1.2 redo: every sign-off item, step 0 factors (0.87 / 1.11) next to 0.85 / 1.16."""
    a = {(i["class"], i["item"]): i for i in J(P + "/verdict.json")["items"]}
    o = ["| 类 | 项 | 0.87 / 1.11 | 0.85 / 1.16 | 上限 | 过没过 |", "| --- | --- | --- | --- | --- | --- |"]
    for i in J(A + "/reports/n2_v12/verdict.json")["items"]: o.append(f"| {i['class']} | {i['item']} | {num(a[i['class'], i['item']]['value'])} | {num(i['value'])} | {i['limit']} | {'过' if i['pass'] else '**没过**'} |")
    return o
def hold():
    """v1.2 trial: hold uncertainty 0.25 against 0.10 ns, both extracted with 0.85 / 1.16."""
    R = []
    for d, log in (("n2_v12", "n2"), ("n2_h10", "n2_h10")):
        m = J(A + f"/reports/{d}/metrics.json"); c = J(A + f"/reports/{d}/sta_signoff.json")["corners"]
        x = "design__instance__%s__class:timing_repair_buffer"; tl = open(A + f"/flow/logs/{log}.log").read()
        s, h = min(c, key=lambda k: c[k]["setup_ws"]), min(c, key=lambda k: c[k]["hold_ws"])
        R.append([" + ".join(re.findall(r"RSZ-0032\] Inserted (\d+) hold buffers", tl)), m[x % "count"], f"{m[x % 'area']:.0f}", f"{m['design__instance__area__stdcell']:.0f}", f"{100*m[x % 'area']/m['design__instance__area__stdcell']:.1f}%",
                  f"{c[s]['setup_ws']:+.3f}（{s}）", f"{c[h]['hold_ws']:+.3f}（{h}）", f"{max(v['skew'] for v in c.values()):.3f}", f"{sum(v['slew_vio'] for v in c.values())} / {sum(v['cap_vio'] for v in c.values())}"])
    n = ["修保持插的缓冲器（个，布局后 + 全局布线后）", "修时序的缓冲器，全部（个）", "修时序的缓冲器面积（µm²）", "单元总面积（µm²）", "修时序的缓冲器占单元面积", "最差 setup（ns）", "最差 hold（ns，已扣各自的不确定度）", "最差 skew（ns）", "9 个 corner 的 slew / cap 违例"]
    return ["| 项 | hold 0.25 ns（现在的签核标准） | hold 0.10 ns（试跑） |", "| --- | --- | --- |"] + [f"| {k} | {a} | {b} |" for k, a, b in zip(n, *R)]
t = open(sys.argv[1]).read()
for k, f in (("VERDICT", verdict), ("CORNERS", corners), ("NEG", neg), ("RCX", rcx), ("FIT", fit), ("CORNERS_V12", lambda: corners("n2_v12")), ("VERDICT_V12", verdict_cmp), ("HOLD", hold)): t = t.replace("{{" + k + "}}", "\n".join(f()))
n = [J(f)["caught"] for f in [f for f in glob.glob(A + "/reports/neg/*/result.json") if "/unc_" not in f]]; assert all(n); t = t.replace("{{NNEG}}", str(len(n)))
assert "{{" not in t; open(sys.argv[2], "w").write(t)
