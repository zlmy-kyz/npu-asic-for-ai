#!/usr/bin/env python3
"""Put the numbers of reports/formal/<tag> into the @@...@@ fields of reports/formal.md.  usage: fill_report.py <tag>"""
import json, os, re, sys
A = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); d = f"{A}/reports/formal/{sys.argv[1]}"; r = json.load(open(d + "/result.json")); c = json.load(open(d + "/counter_examples.json")); l = open(d + "/lec.log").read()
assert r["points_equal"] == r["points"] == 16447 and r["side_proofs_done"] == r["side_proofs"] and l.rstrip().endswith("EQUIVALENT") and "NOT" not in l.rstrip().split("\n")[-1]
NAME = {"gate_array": "阵列换一个门", "gate_pp": "后处理换一个门", "gate_dma": "DMA 换一个门", "gate_ctrl": "控制器换一个门", "gate_small_mul": "近路小乘法器最低一列换一个门", "gate_small_mul_abc": "同上，关掉随机比较，只靠 ABC", "clock_ff": "一个触发器的时钟反相", "clock_sram": "一个 `A_CLK` 反相",
        "sram_din": "对调两根 `A_DIN`", "sram_bist": "一个 `A_BIST_EN` 改接 1", "sram_dly": "一个 `A_DLY` 改接 0", "job_code": "`job` 的独热码对调两位", "copies_merged": "两份故意复制的寄存器并成一份", "table_const": "表：会变的位写成常数", "table_unused": "表：有人用的位写成没人用", "table_line": "表：删掉一行"}
assert set(c) == set(NAME), set(NAME) ^ set(c); ok = sum(x["caught"] for x in c.values())
row = lambda n, x: f"| {NAME[n]} | {'抓到' if x['caught'] else '**没抓到**'} | " + (f"报 {x['reported_count']} 个点：" if x["expected"][0] == "different" else "停在配对或时钟检查：") + "、".join(f"`{y}`" for y in x["reported"][:3]) + ("……" if x["reported_count"] > 3 else "") + " |"
t = ["| 改坏什么 | 结果 | 报在哪里 |", "| --- | --- | --- |"] + [row(n, c[n]) for n in NAME]
m = re.search(r"peak memory (\d+) KB, ([\d.]+) s", open(d + "/time.txt").read())
F = {"NEG": f"{ok} 个，" + ("全部抓到，报出来的点都在改的地方" if ok == len(c) else "**有没抓到的**"), "TIME": f"{float(m[2]):.0f} 秒，最高 {int(m[1]) / 1e6:.1f} GB", "SHAPE": re.search(r"same shape: (\d+)", l)[1], "X": re.search(r"left free: (\d+)", l)[1], "NEGTABLE": "\n".join(t)}
p = A + "/reports/formal.md"; s = open(p).read()
for k, v in F.items(): s = s.replace(f"@@{k}@@", v)
assert "@@" not in s; open(p, "w").write(s); print("ok", ok, "of", len(c))
