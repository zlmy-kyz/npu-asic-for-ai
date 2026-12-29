#!/usr/bin/env python3
"""Counter-example for the equivalence check: copy a netlist and change the
type of exactly one cell instance (same pins, different function).
usage: mutate_netlist.py IN.v OUT.v INSTANCE FROM_CELL TO_CELL"""
import re, sys
src, out, inst, frm, to = sys.argv[1:6]
t = open(src).read()
pat = re.compile(r'\b' + re.escape(frm) + r'(\s+)' + re.escape(inst) + r'(\s*\()')
hits = pat.findall(t)
if len(hits) != 1:
    sys.exit(f'ERROR: {frm} {inst} found {len(hits)} times, expected 1')
open(out, 'w').write(pat.sub(lambda m: to + m.group(1) + inst + m.group(2), t, count=1))
print(f'OK: {inst}: {frm} -> {to}; wrote {out}')
