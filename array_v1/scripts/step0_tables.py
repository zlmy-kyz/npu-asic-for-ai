#!/usr/bin/env python3
"""Fill the data tables of reports/step0.md from the raw results, so that no
number in them is typed by hand. usage: step0_tables.py TEMPLATE.md OUT.md
Template lines {{VERDICT}}, {{CORNERS}}, {{NEG}}, {{RCX}}, {{FIT}} are replaced."""
import glob, json, os, sys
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
def corners():
    o = ["| corner | setup 最差（ns） | hold 最差（ns） | 原始 skew（ns） | max slew | max cap |", "| --- | --- | --- | --- | --- | --- |"]
    return o + [f"| {c} | {r['setup_ws']:+.3f} | {r['hold_ws']:+.3f} | {r['skew']:.3f} | {r['slew_vio']} | {r['cap_vio']} |" for c, r in J(P + "/sta_signoff.json")["corners"].items()]
def neg():
    o = ["| 反例 | 弄坏了什么 | 判决里该报的项：正常 → 弄坏后 | 报没报 |", "| --- | --- | --- | --- |"]
    for f in sorted(glob.glob(A + "/reports/neg/*/result.json")):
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
t = open(sys.argv[1]).read()
for k, f in (("VERDICT", verdict), ("CORNERS", corners), ("NEG", neg), ("RCX", rcx), ("FIT", fit)): t = t.replace("{{" + k + "}}", "\n".join(f()))
n = [J(f)["caught"] for f in glob.glob(A + "/reports/neg/*/result.json")]; assert all(n); t = t.replace("{{NNEG}}", str(len(n)))
assert "{{" not in t; open(sys.argv[2], "w").write(t)
