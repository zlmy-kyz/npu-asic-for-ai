#!/usr/bin/env python3
"""Turn the logs of lvs.sh into OUT/lvs_result.json. count = netgen error count
as LibreLane computes it (librelane.steps.netgen.get_metrics on the JSON report);
a run is complete only if every tool exited 0, both end marks are there, and the
report compares the top cell and ends with a "Final result" line."""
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
json.dump(r, open(os.path.join(o, "lvs_result.json"), "w"), indent=1)
print("lvs count", r["count"], "complete", r["complete"], r["final"], f"{r['seconds']}s")
sys.exit(2 if r["count"] is None else (1 if r["count"] else 0))
