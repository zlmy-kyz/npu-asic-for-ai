#!/usr/bin/env python3
"""stage_final.py <state_in.json> <out>        copy the netlists, GDS, ODB and SPEF of a flow state
                                               into <out>, laid out like a run's final/
stage_final.py --compare <staged> <final>      exit 2 unless all of them are identical in final/"""
import filecmp, json, os, shutil, sys
if sys.argv[1] == "--compare":
    a, b = sys.argv[2:]; n = 0
    for d, _, fs in os.walk(a):
        for f in fs:
            r = os.path.relpath(os.path.join(d, f), a); q = os.path.join(b, r)
            if not os.path.exists(q) or not filecmp.cmp(os.path.join(a, r), q, shallow=False): sys.exit(f"staged {r} is not the file in final/")
            n += 1
    if n != 7: sys.exit(f"{n} staged files, expected 7")
    print("staged inputs identical to final/:", n, "files")
else:
    s = json.load(open(sys.argv[1])); o = sys.argv[2]
    items = [(k, s[k]) for k in ("nl", "pnl", "gds", "odb")] + [("spef/" + k.rstrip("_*"), p) for k, p in s["spef"].items()]
    for d, p in items: os.makedirs(f"{o}/{d}"); shutil.copy(p, f"{o}/{d}/")
