#!/usr/bin/env python3
"""Did our KLayout runs execute every rule of the PDK decks?

usage: rule_coverage.py OUT.json OUT.md  DECK.json ...  REF_DIR
REF_DIR: a run of the PDK's own runner with everything on, on the SRAM macro alone (which rules are executed
does not depend on the layout, only on the deck and its options)
  run_drc.py --path=MACRO.gds --topcell=MACRO --run_dir=REF_DIR --antenna
(density, extra rules = maximal, offgrid, angle and recommended rules are on by
default there). A KLayout report lists every rule that was executed, also those
with no violation, so the comparison is between the two lists of rule names.
missing = rules the reference executed and we did not. Also listed: rule names
written literally in the deck sources that neither run executed, with the file.
"""
import glob, json, os, re, sys
import xml.etree.ElementTree as ET
oj, om = sys.argv[1:3]; ours = {}; ref = {}
D = "/foss/pdks/ihp-sg13g2/libs.tech/klayout/tech/drc"
for f in sys.argv[3:-1]:
    j = json.load(open(f)); assert j["complete"], f
    ours[j["deck"]] = set(j["rule_names"])
R = sys.argv[-1]
for f in glob.glob(R + "/*.lyrdb"):
    n = os.path.basename(f)
    s = {c.find("name").text for c in ET.parse(f).getroot().find("categories").findall("category")}
    ref[n] = s
logs = "".join(open(f, errors="replace").read() for f in glob.glob(R + "/*.log"))
U = set().union(*ours.values()); V = set().union(*ref.values())
lit = {}; allf = sorted(glob.glob(D + "/**/*.drc", recursive=True))
for f in allf:
    t = "\n".join(l for l in open(f, errors="replace").read().split("\n") if not l.strip().startswith("#"))
    for m in re.findall(r"\boutput\(\s*(['\"])([^'\"#]+?)\1", t): lit.setdefault(m[1], set()).add(os.path.relpath(f, D))
    for m in re.findall(r"output_(?:local|global)_density_violations?\([^,]+,\s*[^,]+,\s*(['\"])([^'\"#]+?)\1", t): lit.setdefault(m[1], set()).add(os.path.relpath(f, D))
main_src = open(D + "/ihp-sg13g2.drc").read(); inc = set(re.findall(r"# %include (\S+)", main_src))
tables = {os.path.relpath(f, D) for f in allf if "/rule_decks/" in f}
own = {"rule_decks/antenna.drc", "rule_decks/density.drc", "rule_decks/sg13g2_maximal.drc"}
r = {"ours": {k: len(v) for k, v in ours.items()}, "ours_total": len(U), "reference_files": {k: len(v) for k, v in ref.items()}, "reference_total": len(V),
     "missing": sorted(V - U), "missing_count": len(V - U), "extra": sorted(U - V), "reference_end_marks": len(re.findall("completed in", logs)),
     "table_files": len(tables), "table_files_not_used": sorted(tables - inc - own),
     "literal_not_executed": {k: sorted(v) for k, v in sorted(lit.items()) if k not in U and k not in V},
     "recommended_executed": sorted(x for x in U if re.search(r"[a-z0-9]R$", x))}
json.dump(r, open(oj, "w"), indent=1)
with open(om, "w") as h:
    for k, v in ours.items(): print(f"### {k}（{len(v)} 条）\n\n{', '.join(sorted(v))}\n", file=h)
print({k: v for k, v in r.items() if k not in ("literal_not_executed",)}); print("literal, not executed:", r["literal_not_executed"])
sys.exit(1 if r["missing_count"] else 0)
