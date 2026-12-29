"""Is the 32-bit accumulator adder a parallel-prefix adder or ripple carry?

Counts gates, not time, so the answer does not depend on sizing or load: for
every PE, the longest chain of gates from flip-flop acc[0] to the D pin of
acc[j]. In a ripple-carry adder the carry of bit 0 passes every bit, so the
depth grows by about one gate per bit; in a parallel-prefix adder it grows with
log2. Buffers and inverters are not counted.

usage: adder_depth.py <netlist.nl.v> [--max-slope 0.5]
exit code 1 if the growth from acc[8] to acc[31] is above --max-slope gates per
bit in any PE, 2 if the accumulator registers are not all found.
"""
import re, sys
from collections import defaultdict
from functools import lru_cache

sys.setrecursionlimit(100000)
txt = re.sub(r"\(\*.*?\*\)", "", open(sys.argv[1]).read(), flags=re.S)
lim = float(sys.argv[sys.argv.index("--max-slope") + 1]) if "--max-slope" in sys.argv else 0.5
norm = lambda s: re.sub(r"\s+", "", s).lstrip("\\")
alias = {norm(a): norm(b) for a, b in re.findall(r"^\s*assign\s+(\S+(?:\s*\[\d+\])?)\s*=\s*(\S+(?:\s*\[\d+\])?)\s*;", txt, re.M)}
drv, ffd = {}, {}
for cell, inst, body in re.findall(r"^\s*([A-Z][A-Z0-9]+)\s+(\S+)\s*\((.*?)\);", txt, re.S | re.M):
    p = {k: norm(v) for k, v in re.findall(r"\.(\w+)\s*\((.*?)\)(?=\s*(?:,|$))", body.strip(), re.S)}
    if cell.startswith("DFF"): ffd[p["Q"]] = p["D"]
    elif "Y" in p: drv[p["Y"]] = (0 if re.match(r"(INV|BUF|CLK)", cell) else 1, [v for k, v in p.items() if k != "Y"])
pes = defaultdict(dict)
for q in ffd:
    if m := re.fullmatch(r"(.*u_pe\.)acc\[(\d+)\]", q): pes[m.group(1)][int(m.group(2))] = q
bad = [p for p, b in pes.items() if sorted(b) != list(range(32))]
if not pes or bad: print("accumulator registers not found:", bad or "none at all"); sys.exit(2)
worst, rows = 0, []
for pe, b in sorted(pes.items()):
    @lru_cache(None)
    def dep(n):
        n = alias.get(n, n)
        if n == b[0]: return 0
        if n not in drv: return None
        d = [x for x in map(dep, drv[n][1]) if x is not None]
        return max(d) + drv[n][0] if d else None
    dd = [dep(ffd[b[j]]) for j in range(32)]
    s = (dd[31] - dd[8]) / 23; worst = max(worst, s); rows.append((pe, dd, s))
pe, dd, s = max(rows, key=lambda r: r[2])
print(f"{len(rows)} PEs; worst {pe} gates from acc[0] to acc[j].D: " + " ".join(f"{j}:{dd[j]}" for j in (1, 4, 8, 12, 16, 20, 24, 28, 31)))
print(f"growth acc[8] -> acc[31]: {worst:.2f} gates per bit -> {'RIPPLE CARRY' if worst > lim else 'parallel prefix'}")
sys.exit(worst > lim)
