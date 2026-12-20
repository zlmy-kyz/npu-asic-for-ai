"""Classify the setup paths in an OpenROAD max.rpt by pipeline stage (spec v1).
Stage 1 = a_q/b_q (wrapper input regs, i.e. upstream PE forwarding regs) -> prod_q
          (multiplier);
Stage 2 = prod_q / acc / en_out / clr_out -> acc (accumulate loop: adder + clr/en select).
Register names are recovered from the final netlist (Q net name, or the output
port that the Q net's output buffer drives).
usage: path_stages.py <final nl .v> <max.rpt> [<max.rpt> ...]
Prints, per report: worst slack and arrival per stage, and the worst path of each
stage split into launch clock / clk->Q / logic / logic depth."""
import re, sys
nl = open(sys.argv[1]).read()
inst_re = re.compile(r"(sky130_fd_sc_hd__\w+)\s+(\S+)\s*\((.*?)\);", re.S)
pin_re = re.compile(r"\.(\w+)\(\s*([^()]*?)\s*\)")
OUT = {"X", "Y", "Q", "Q_N"}
cells = {}; readers = {}
for cell, name, body in inst_re.findall(nl):
    name = name.lstrip("\\"); pins = {p: n.strip().lstrip("\\").strip() for p, n in pin_re.findall(body)}
    cells[name] = (cell, pins)
    for p, n in pins.items():
        if p not in OUT:
            readers.setdefault(n, []).append(name)
ports = set()
for m in re.finditer(r"^\s*output\s+(?:\[(\d+):(\d+)\]\s+)?(\w+)\s*;", nl, re.M):
    if m.group(1):
        for i in range(int(m.group(2)), int(m.group(1)) + 1): ports.add(f"{m.group(3)}[{i}]")
    else: ports.add(m.group(3))

def regname(inst):
    cell, pins = cells[inst]
    q = pins.get("Q", "")
    if not re.match(r"net\d+$", q): return q
    for r in readers.get(q, []):
        c, p = cells[r]
        o = p.get("X") or p.get("Y")
        if "buf" in c and o in ports: return o
        if "buf" in c and o and re.match(r"net\d+$", o):
            for r2 in readers.get(o, []):
                c2, p2 = cells[r2]; o2 = p2.get("X")
                if o2 in ports: return o2
    return q

def kind(n):
    if re.match(r"(a_q|b_q)\[", n): return "ab"
    if "prod_ext" in n or "prod_q" in n: return "prod"
    if n.startswith("acc[") or "u_pe.acc" in n or "acc_s" in n or "acc_c" in n: return "acc"
    if re.match(r"(a_out|b_out)", n): return "fwd"
    if n in ("en_out", "clr_out", "en_q", "clr_q") or "en_out" in n or "clr_out" in n: return "ctrl"
    return "other:" + n

for rpt in sys.argv[2:]:
    txt = open(rpt).read()
    blocks = txt.split("Startpoint: ")[1:]
    stages = {}
    for b in blocks:
        sp = b.split()[0]; ep = re.search(r"Endpoint: (\S+)", b).group(1)
        if sp not in cells or ep not in cells: continue
        sl = float(re.search(r"([-\d.]+)\s+slack", b).group(1))
        arr = float(re.search(r"([-\d.]+)\s+data arrival time", b).group(1))
        s, e = kind(regname(sp)), kind(regname(ep))
        st = "stage1 mult (a/b -> prod_q)" if (s == "ab" and e == "prod") else \
             "stage2 acc loop (-> acc)" if e == "acc" else \
             "forwarding (-> a_out/b_out)" if e == "fwd" else f"other ({s} -> {e})"
        if st not in stages or sl < stages[st][0]:
            # breakdown of this path
            rows = re.findall(r"\s([-\d.]+)\s+([-\d.]+)\s+[\^v]\s+(\S+)\s+\((\S+)\)", b.split("data arrival time")[0])
            ck = q = lg = 0.0; lv = 0; launched = False
            for d, t, pin, cname in rows:
                d = float(d)
                if not launched:
                    if pin.endswith("/Q"): q = d; launched = True
                    else: ck += d
                    continue
                lg += d
                if pin.rsplit("/", 1)[-1] in OUT: lv += 1
            stages[st] = (sl, arr, regname(sp), regname(ep), ck, q, lg, lv)
    print(f"== {rpt}")
    for st, (sl, arr, a, z, ck, q, lg, lv) in sorted(stages.items(), key=lambda x: x[1][0]):
        print(f"  {st:34s} worst slack {sl:7.3f}  arrival {arr:6.3f}  ({a} -> {z}); launch clk {ck:.2f} + clk->Q {q:.2f} + logic {lg:.2f} ns over {lv} cells")
