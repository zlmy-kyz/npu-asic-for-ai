#!/usr/bin/env python3
"""Counter-examples of the equivalence check (TASK.md, step 4): one thing broken at a time, in the netlist or in the pairing table.
usage (container): neg.py GOLD.json NETLIST.v PAIRING.txt WORK OUT.json [case ...]
Each case names what has to be reported. "different": simulation or abc must call these points different (--quick: simulation is enough);
"pairing": the pairing or clock check must stop with this message."""
import json, os, re, shutil, subprocess, sys
gold, net, pair, work, out = sys.argv[1:6]; HERE = os.path.dirname(os.path.abspath(__file__)); T = open(net).read(); P = open(pair).read(); M = "RM_IHPSG13_1P_1024x64_c2_bm_bist"
def inst(n): m = re.search(r"^\s*(\w+)\s+\\" + re.escape(n) + r"\s+\(.*?\);", T, re.M | re.S); assert m, n; return m
def put(m, new): assert new != m[0]; return T[:m.start()] + new + T[m.end():]
def ff(q):       # the flip-flop that drives this net
    i = T.index(f".Q(\\{q} )"); j = T.rindex("\n  DFFQX1 ", 0, i); return re.compile(r"\n  DFFQX1 (\S+)\s+\(.*?\);", re.S).match(T, j)
def pin(b, p): return re.search(r"\." + p + r"\(\s*(.*?)\s*\)(?=,|\s*\))", b, re.S)
def driver(net_):
    i = re.search(r"\.Y\(\s*" + re.escape(net_) + r"\s*\)", T).start(); j = max(m for m in (T.rfind("\n  " + c, 0, i) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ")); return re.compile(r"\n  (\w+) (\S+)\s+\(.*?\);", re.S).match(T, j)
SWAP = {"NAND2": "NOR2", "NOR2": "NAND2", "XOR2": "XNOR2", "XNOR2": "XOR2", "AND2": "OR2", "OR2": "AND2", "XOR3": "XNOR3", "XNOR3": "XOR3", "INV": "BUF", "BUF": "INV", "NAND3": "NOR3", "NOR3": "NAND3", "AOI21": "OAI21", "OAI21": "AOI21"}
def other(c):
    b, x = re.match(r"(\w+?)(X\d+)$", c).groups(); return SWAP[b] + "X2" if b in SWAP else None
def gate(block, n=0.5):
    """one gate of this block replaced by its counterpart"""
    L = [m for m in re.finditer(r"\n  (NAND2X\d+) \\(" + re.escape(block) + r"\S*)\s+\(", T)]; m = L[int(len(L) * n)]; return T[:m.start(1)] + other(m[1]) + T[m.end(1):], f"{m[2]}: {m[1]} -> {other(m[1])}"
def last_gate(q):
    """the gate in front of this register"""
    d = pin(ff(q)[0], "D")[1]; m = driver(d); assert other(m[1]), m[1]; return T[:m.start(1)] + other(m[1]) + T[m.end(1):], f"{m[2]} before {q}: {m[1]} -> {other(m[1])}"
def inv_clock(m, p):
    c = pin(m[0], p); return put(m, m[0].replace(c[0], f".{p}(neg_clk)", 1) + f"\n  INVX1 neg_inv (\n    .A({c[1]}),\n    .Y(neg_clk)\n  );"), f"{p} of {m[0].split()[1]} inverted"
def sram(n, p, f): m = inst(n); c = pin(m[0], p); new = f(c[1]); assert new != c[1]; return put(m, m[0].replace(c[0], f".{p}({new})", 1)), f"{n}/{p}"
def swap(v, i, j): x = [y.strip("\n ") for y in v.strip("{} \n").split(",")]; x = x[::-1]; x[i], x[j] = x[j], x[i]; return "{" + ", ".join(y + " " if y.startswith("\\") else y for y in x[::-1]) + "}"
def swap_d(a, b):
    x, y = ff(a), ff(b); x, y = sorted((x, y), key=lambda m: m.start()); p, q = pin(x[0], "D")[0], pin(y[0], "D")[0]
    return T[:x.start()] + x[0].replace(p, q, 1) + T[x.end():y.start()] + y[0].replace(q, p, 1) + T[y.end():], f"next state of {a} and {b} exchanged"
def merged(a, b):
    m = ff(b); t = T[:m.start()] + T[m.end():]; return t.replace(f"\\{b} ", f"\\{a} "), f"{b} taken out, its loads moved to {a}"
def table(old, new): assert P.count(old + "\n") == 1, old; return P.replace(old + "\n", new + "\n" if new else ""), f"table: '{old}' -> '{new}'"
U = "u_pp.g_lane[0].u_lane."; W = "u_buf.g_act[1].u_ram.u_macro"
CASES = {  # name: (kind of file, change, what must happen, pattern)
    "gate_array": ("net", lambda: gate("u_array.g_row[3]"), "different", r"^u_array\.g_row\[3\]"), "gate_pp": ("net", lambda: last_gate(U + "hi4[20]"), "different", r"^u_pp\.g_lane\[0\]\.u_lane\.hi4\[20\]$"),
    "gate_dma": ("net", lambda: gate("u_dma."), "different", r"^u_dma\."), "gate_ctrl": ("net", lambda: gate("u_ctrl."), "different", r"^(u_ctrl\.|u_buf\.\S*/A_)"),
    "gate_small_mul": ("net", lambda: last_gate(U + "s8[6]"), "different", r"^u_pp\.g_lane\[0\]\.u_lane\.(s8\[6\]|c8\[7\])$"),
    "gate_small_mul_abc": ("net", lambda: last_gate(U + "s8[6]"), "different", r"^u_pp\.g_lane\[0\]\.u_lane\.(s8\[6\]|c8\[7\])$"),      # again without simulation: abc has to find it
    "clock_ff": ("net", lambda: inv_clock(ff("u_dma.load_i"), "CK"), "pairing", r"clock is inverted"), "clock_sram": ("net", lambda: inv_clock(inst(W), "A_CLK"), "pairing", r"A_CLK: clock is inverted"),
    "sram_din": ("net", lambda: sram(W, "A_DIN", lambda v: swap(v, 5, 40)), "different", r"g_act\[1\]\.u_ram\.u_macro/A_DIN\[(5|40)\]$"),
    "sram_bist": ("net", lambda: sram(W, "A_BIST_EN", lambda v: "1'h1"), "different", r"g_act\[1\]\.u_ram\.u_macro/A_BIST_EN$"), "sram_dly": ("net", lambda: sram(W, "A_DLY", lambda v: "1'h0"), "different", r"g_act\[1\]\.u_ram\.u_macro/A_DLY$"),
    "job_code": ("net", lambda: swap_d("u_dma.job[1]", "u_dma.job[2]"), "different", r"^u_dma\.job one-hot bit [12]$"),
    "copies_merged": ("net", lambda: merged(U + "m_in[7]", "u_pp.g_lane[1].u_lane.m_in[7]"), "pairing", r"gold register u_pp\.g_lane\[1\]\.u_lane\.m_in\[7\]: 0 partners"),
    "table_const": ("table", lambda: table(f"unused {U}s3[63]", f"const {U}s3[63] 0"), "different", r"s3\[63\] stays 0$"), "table_unused": ("table", lambda: table(f"const {U}c3[9] 0", f"unused {U}c3[9]"), "different", r"^u_pp\.g_lane\[0\]\.u_lane\."),
    "table_line": ("table", lambda: table("unused u_buf.win[3]", ""), "pairing", r"gold register u_buf\.win\[3\]: 0 partners")}
res = json.load(open(out)) if os.path.exists(out) and len(sys.argv) > 6 else {}; ok = True
for n in sys.argv[6:] or CASES:
    f, ch, kind, pat = CASES[n]; w = f"{work}/{n}"; shutil.rmtree(w, ignore_errors=True); os.makedirs(w); t, note = ch(); g, p = net, pair
    if f == "net":
        g = f"{w}/bad.v"; open(g, "w").write(t)
        if os.path.exists(net + ".json"): os.symlink(os.path.abspath(net + ".json"), g + ".json")      # names only
    else: p = f"{w}/pairing.txt"; open(p, "w").write(t)
    q = subprocess.run([sys.executable, HERE + "/lec.py", gold, g, p, w + "/out", "--no-sim" if n.endswith("_abc") else "--quick"], capture_output=True, text=True); o = q.stdout; j = f"{w}/out/result.json"
    if kind == "pairing": hit = [l.strip() for l in o.split("\n") if re.search(pat, l)]; good = q.returncode == 2 and bool(hit); rest = []
    else: d = json.load(open(j))["different"] if os.path.exists(j) else []; hit = [x for x in d if re.search(pat, x)]; rest = [x for x in d if x not in hit]; good = q.returncode == 1 and bool(hit) and not rest
    res[n] = {"change": note, "expected": [kind, pat], "caught": good, "reported": hit[:8], "reported_count": len(hit), "elsewhere": rest[:8], "exit": q.returncode}; ok &= good
    print(n, "caught" if good else "NOT CAUGHT", note, hit[:3], "elsewhere:", rest[:4], "" if good else q.stderr[-300:], flush=True); json.dump(res, open(out, "w"), indent=1); shutil.rmtree(w)
sys.exit(not ok)
