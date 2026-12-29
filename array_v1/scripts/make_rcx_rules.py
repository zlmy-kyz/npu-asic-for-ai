#!/usr/bin/env python3
"""Proposed min / max OpenRCX rules (step 0, to be confirmed by the user): the
PDK's IHP_rcx_patterns.rules with every capacitance multiplied by one factor.
usage: make_rcx_rules.py PDK_RULES OUT_DIR
Factors: the smallest min/nom and the largest max/nom ratio of the coupling
coefficients in the PDK's own magic rule files (0.87 and 1.11). Resistance is
untouched; LibreLane takes it from the LEF (-lef_res), which holds the maximum
sheet resistance of the process specification."""
import hashlib, sys
src, out = sys.argv[1:]; t = open(src).read()
for name, f in (("min", 0.87), ("max", 1.11)):
    r = []; n = 0
    for l in t.split("\n"):
        w = l.split()
        if len(w) == 4 and l[0].isdigit():       # distance, coupling, fringe, resistance
            w[1], w[2] = (f"{float(x)*f:.6g}" for x in w[1:3]); l = " ".join(w); n += 1
        r.append(l)
    open(f"{out}/patterns_{name}.rules", "w").write("\n".join(r)); print(name, f, n, "rows; source sha256", hashlib.sha256(t.encode()).hexdigest())
