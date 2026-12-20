"""Split the worst ss setup path into multiplier / adder+select parts.

A cell counts as 'multiplier' if its logic cone depends only on the a/b input
registers (a_q, b_q). The first cell whose cone also sees the acc register or
the en/clr control is where the accumulate adder (and clr/en select) begins.
usage: path_breakdown.py <final netlist .v> <max.rpt>
"""
import re, sys
from collections import defaultdict

nl, rpt = sys.argv[1], sys.argv[2]
src = open(nl).read()
OUTPINS = {"X", "Y", "Q", "Q_N", "HI", "LO", "COUT", "SUM"}
inst_re = re.compile(r"(sky130_fd_sc_hd__\w+)\s+(\S+)\s*\((.*?)\);", re.S)
pin_re = re.compile(r"\.(\w+)\(\s*([^()]*?)\s*\)")
drv = {}             # net -> instance
ins = {}             # instance -> (cell, [input nets])
for cell, name, body in inst_re.findall(src):
    name = name.lstrip("\\")
    pins = pin_re.findall(body)
    inputs = []
    for p, n in pins:
        n = n.strip().lstrip("\\")
        if not n:
            continue
        if p in OUTPINS:
            drv[n] = name
        else:
            inputs.append((p, n))
    ins[name] = (cell, inputs)

def is_ff(cell):
    return "df" in cell.split("__")[1][:4] or cell.endswith(("edfxtp_1", "dfxtp_1"))

memo = {}
def taint(net, depth=0):
    """True if net depends on a register other than a_q/b_q (or on a port)."""
    if net in memo:
        return memo[net]
    if re.match(r"(a_q|b_q)\[\d+\]$", net):
        memo[net] = False; return False
    d = drv.get(net)
    if d is None:          # primary input / constant
        memo[net] = not net.startswith(("1'b", "clk"))
        return memo[net]
    cell, inputs = ins[d]
    if "dfxtp" in cell or "edfxtp" in cell or "dfrtp" in cell:
        memo[net] = True; return True   # some other register
    memo[net] = False
    r = any(taint(n, depth + 1) for p, n in inputs if p not in ("CLK",))
    memo[net] = r
    return r

def out_net(inst):
    # find the net this instance drives
    for n, i in drv.items():
        if i == inst:
            return n

# parse first path in report
lines = open(rpt).read().split("Startpoint:")[1].splitlines()
rows = []
for ln in lines:
    m = re.match(r"\s*(?:\d+\s+)?(?:[\d.]+\s+)?([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\^v])\s+(\S+)\s+\((\S+)\)", ln)
    if m:
        rows.append((m.group(5), m.group(6), float(m.group(2))))
    if "data arrival time" in ln:
        break
# rows: (pin, cell, incr)
parts = defaultdict(float)
seen_launch = False
cur_part = None
detail = []
for pin, cell, incr in rows:
    if "/" not in pin:          # clock input port
        parts["clock network (launch)"] += incr; continue
    inst = pin.rsplit("/", 1)[0]
    if "clkbuf" in cell and not seen_launch:
        parts["clock network (launch)"] += incr; continue
    if pin.endswith("/CLK"):
        parts["clock network (launch)"] += incr; seen_launch = True; continue
    if pin.endswith("/Q"):
        parts["launch flop clk->Q"] += incr; continue
    if pin.endswith("/D"):
        parts["wire into acc flop D"] += incr; continue
    n = out_net(inst)
    part = "adder + clr/en select" if (n and taint(n)) else "multiplier"
    parts[part] += incr
    if pin.split("/")[1] in OUTPINS:
        detail.append((inst, cell.replace("sky130_fd_sc_hd__", ""), part))
total = sum(parts.values())
for k in ["clock network (launch)", "launch flop clk->Q", "multiplier", "adder + clr/en select", "wire into acc flop D"]:
    print(f"{k:28s} {parts[k]:7.3f} ns")
print(f"{'arrival':28s} {total:7.3f} ns")
mult_cells = sum(1 for d in detail if d[2] == "multiplier")
print(f"cells on path: {len(detail)} (multiplier {mult_cells}, adder/select {len(detail)-mult_cells})")
first_add = next((d for d in detail if d[2] != "multiplier"), None)
print("first cell that sees acc/ctrl:", first_add)
