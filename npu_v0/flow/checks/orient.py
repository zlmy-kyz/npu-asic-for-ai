# FS="<odb> ..." [OUT=<json>]      openroad -exit -no_init -no_splash -python orient.py
# Counts the cells that stand upside down: their power rail lies on the ground rail of the row. OpenROAD's check_placement does not
# look at this, the router does not either; only LVS sees it. Counter-example: step 50 of full run 1 has 509.
import collections, json, os, re
import odb
res = {}
for f in os.environ["FS"].split():
    db = odb.dbDatabase.create(); odb.read_db(db, f); b = db.getChip().getBlock(); rows = {r.getBBox().yMin(): r.getOrient() in ("R0", "MY") for r in b.getRows()}
    bad = []; off = []; n = 0
    for i in b.getInsts():
        if i.getMaster().isBlock() or not i.isPlaced(): continue
        y = i.getBBox().yMin(); n += 1
        if y not in rows: off.append(i.getName())
        elif (i.getOrient() in ("R0", "MY")) != rows[y]: bad.append((i.getName(), i.getMaster().getName()))
    res[f] = {"cells": n, "upside_down": len(bad), "off_row": len(off), "kinds": dict(collections.Counter(re.sub(r"[\d_].*", "", x[0]) for x in bad)), "masters": dict(collections.Counter(x[1] for x in bad)), "list": bad}
    print(f, "cells", n, "upside down", len(bad), res[f]["kinds"], res[f]["masters"], "off the rows", len(off), flush=True)
if os.environ.get("OUT"): json.dump(res, open(os.environ["OUT"], "w"), indent=1)
