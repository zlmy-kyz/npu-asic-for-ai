#!/usr/bin/env python3
"""usage: router_antennas.py <check_antennas report, plain or .gz> > list     one line "net<TAB>instance/pin" for every gate with a violation"""
import gzip, re, sys
p = sys.argv[1]; t = (gzip.open(p, "rt") if p.endswith(".gz") else open(p)).read(); net = pin = None; out = []; cl = lambda s: s.replace("\\", "")
for l in t.splitlines():
    if l.startswith("Net:"): net = cl(l.split(None, 1)[1].strip())
    elif l.strip().startswith("Pin:"): pin = cl(l.split()[1])
    elif "VIOL" in l and (net, pin) not in out: out.append((net, pin))
print("\n".join("\t".join(x) for x in out))
