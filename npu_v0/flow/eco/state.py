#!/usr/bin/env python3
"""usage: state.py <state_out.json of step 50> <dir made by eco.sh> <out.json>
The state the flow goes on from: the repaired layout in place of the routed one, and the router's violation count from the check of
the whole repaired chip (drc.json) in place of the count from before the repair. No finished check, no state."""
import json, sys
st, o, out = sys.argv[1:]; s = json.load(open(st)); d = json.load(open(o + "/drc.json"))
if not d["complete"] or d["count"] is None: sys.exit("the check of the whole chip did not finish")
was = s["metrics"]["route__drc_errors"]; s["odb"] = o + "/npu_top.odb"; s["metrics"]["route__drc_errors"] = d["count"]
json.dump(s, open(out, "w"), indent=1); print("routing violations", was, "->", d["count"], "| layout", s["odb"])
