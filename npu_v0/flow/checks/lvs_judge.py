#!/usr/bin/env python3
"""Turn the logs of lvs.sh into OUT/lvs_result.json. count = netgen error count
as LibreLane computes it (librelane.steps.netgen.get_metrics on the JSON report);
a run is complete only if every tool exited 0, both end marks are there, and the
report compares the top cell and ends with a "Final result" line.
If netgen ran into the time limit (exit 124), the top level is judged by
lvs_top.py: count = cell types netgen did not find equivalent, or whose pins do
not carry the same names (the two well pins aside: they are paired by
lvs_top.py) + 1 unless the top level is the same circuit with a unique match.
Still complete only if every cell type of the netlist was compared."""
import json, os, re, sys
o, top = sys.argv[1:3]; rc = [int(x) for x in sys.argv[3:6]]
rd = lambda f: open(os.path.join(o, f), errors="replace").read() if os.path.exists(os.path.join(o, f)) else ""
rpt = rd("lvs.rpt"); r = {"exit_magic_prep_netgen": rc, "seconds": int(sys.argv[6]), "count": None}
fin = re.findall(r"^Final result:\s*\n?(.*)$", rpt, re.M)
r["final"] = fin[-1].strip() if fin else None
topline = re.search(rf"Subcircuit summary:\s*\nCircuit 1: {top}\s*\|Circuit 2: {top}", rpt)
r["complete"] = rc == [0, 0, 0] and "EXTRACT_DONE" in rd("ext.log") and "NETGEN_DONE" in rd("netgen.log") and bool(fin) and bool(topline)
r["cells_equivalent"] = len(set(re.findall(r"Device classes (\S+) and \1 are equivalent", rpt)))
try:
    from librelane.steps.netgen import get_metrics
    m = {k: int(v) for k, v in get_metrics(json.load(open(os.path.join(o, "lvs.json")))).items()}
    r["metrics"] = m
    if r["complete"]:
        r["count"] = m["design__lvs_error__count"]
        # belt and braces: the text verdict must agree with a zero
        if r["count"] == 0 and "match uniquely" not in r["final"]: r["count"] = 1
except Exception as e:
    r["error"] = repr(e); r["complete"] = False
t = rd("top.txt"); m = re.search(r"^RESULT: (.*)$", t, re.M); r["top_level"] = m[1] if m else None
n = re.search(r"^nets: layout (\d+) netlist (\d+)", t, re.M); r["top_nets"] = [int(x) for x in n.groups()] if n else None
# the SRAM black boxes: same number on both sides, and every pin of the LEF seen on both sides
M = "RM_IHPSG13_1P_1024x64_c2_bm_bist"; lay = rd(top + ".spice"); q = re.sub(r"\n\+", " ", lay)
sub = re.search(rf"^\.subckt {M} (.*)$", q, re.M); nl = len(re.findall(rf"^X\S+ .*\b{M}\s*$", q, re.M)); ns = len(re.findall(rf"^\s*{M}\s", rd("sch.v"), re.M))
r["black_boxes"] = {"cell": M, "layout": nl, "netlist": ns, "pins_in_layout": len(sub[1].split()) if sub else 0, "pins_in_lef": int(sys.argv[7]) if len(sys.argv) > 7 else None}
bb_ok = nl == ns and nl > 0 and r["black_boxes"]["pins_in_layout"] == r["black_boxes"]["pins_in_lef"]
if rc == [0, 0, 124]:
    r.pop("error", None); r["method"] = "netgen for the cells, lvs_top.py for the top level"
    used = set(re.findall(r"^\s*([A-Z][A-Z0-9]*) (?:\\\S+\s+|\S+\s*)\(", rd("sch.v"), re.M)); eq = set(); bad = set(); seen = set()
    for b in re.split(r"^Subcircuit summary:\s*$", rpt, flags=re.M)[1:]:
        c = re.search(r"Circuit 1: (\S+)\s*\|Circuit 2: (\S+)", b)
        end = re.search(r"^Device classes (\S+) and (\S+) are (not )?equivalent", b, re.M)
        if not c or not end: continue        # cut off by the time limit, or the top level
        seen.add(c[2]); pins = b[b.find("Subcircuit pins:"):end.start()]   # what follows the verdict belongs to the next cell
        rows = re.findall(r"^(\S+)\s*\|(\S+)( \*\*Mismatch\*\*)?\s*$", pins, re.M)
        wrong = [x for x in rows if x[0] != x[1] and not (x[1] in ("VNW", "VPW") and (x[0] == "sub" or x[0].startswith("w_n")))]
        (bad if c[1] != c[2] or end[3] or not re.search(r"^Netlists match (uniquely|with \d+ symmetr)", b, re.M) or len(rows) < 3 or wrong else eq).add(c[2])
    r["cells_used"] = len(used); r["cells_equivalent"] = len(used & eq); r["cells_wrong"] = sorted(used & bad); r["cells_not_compared"] = sorted(used - seen)
    r["complete"] = "EXTRACT_DONE" in rd("ext.log") and len(used) > 10 and used <= seen and bool(m) and bool(n)
    if r["complete"]:
        r["count"] = len(used & bad) + (r["top_level"] != "same circuit, unique match"); r["final"] = f"cells: {len(used & eq)} of {len(used)} equivalent; top level: {r['top_level']}"
elif r["complete"] and r["count"] == 0 and r["top_level"] != "same circuit, unique match":
    r["count"] = 1; r["final"] += " / lvs_top.py: " + str(r["top_level"])
if r["count"] is not None and not bb_ok: r["count"] += 1; r["final"] += " / SRAM black boxes differ"
json.dump(r, open(os.path.join(o, "lvs_result.json"), "w"), indent=1)
print("lvs count", r["count"], "complete", r["complete"], r["final"], f"{r['seconds']}s")
sys.exit(2 if r["count"] is None else (1 if r["count"] else 0))
