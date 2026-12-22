#!/usr/bin/env python3
"""Put every flip-flop of the final netlist into one path class (ISSUES 56).
usage: classify_ffs.py FF_NAMES.json OUT.tcl
FF_NAMES.json: gate flip-flop instance -> all register names of its pair
(RTL and netlist names, from formal/cut_pair.py), so aliases such as
a_q[0] = a_l[...] are known. Writes a Tcl file that sets ::cls(<class>) to a
list of instance names, and prints the count per class. Fails if a flip-flop
fits no class."""
import json, re, sys
RULES = [   # (class, regex on any of the names), first match wins
    ('acc',     r'\.u_pe\.acc\['),
    ('mult',    r'\.u_pe\.(prod_q|prod_ext)\['),
    ('shadow',  r'\.u_pe\.(sh|sh_out)\['),
    ('pe_fwd',  r'\.u_pe\.(a_out|b_out|en_out|clr_out|last_out|last_q)(\[|$)'),
    ('in_reg',  r'^(a_q|b_q)\[|^(valid_q|first_q|last_q)$'),
    ('skew',    r'^g_skew\['),
    ('drain_ctrl', r'^u_drain\.'),
]
names = json.load(open(sys.argv[1]))
cls = {c: [] for c, _ in RULES}; bad = []
for inst, ns in names.items():
    for c, rx in RULES:
        if any(re.search(rx, n) for n in ns):
            cls[c].append(inst); break
    else:
        bad.append((inst, ns[:4]))
with open(sys.argv[2], 'w') as f:
    for c, insts in cls.items():
        f.write(f'set ::cls({c}) {{' + ' '.join('{' + i + '}' for i in sorted(insts)) + '}\n')
for c, insts in cls.items():
    print(f'{c:11s} {len(insts)}')
print(f'total       {sum(len(v) for v in cls.values())}')
if bad:
    print(f'{len(bad)} unclassified, e.g. {bad[:5]}'); sys.exit(1)
