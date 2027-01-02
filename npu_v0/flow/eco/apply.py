# F=<step 50 odb> LIST=<eco/changes.json> OUT=<odb> STAGE=<cells|all>     openroad -exit -no_init -no_splash -python apply.py
# Makes every change of the in-place repair from one list: vias turned, buffers made wider with their wires led to the new pins,
# jumpers. STAGE=cells leaves the jumpers out (plan_jumpers.py reads that layout). Stops at anything that is not as the list says.
import json, os, sys
import odb
sys.path.insert(0, "/work/npu_v0/flow/eco")
from wires import *
E = os.environ; j = json.load(open(E["LIST"])); db = odb.dbDatabase.create(); odb.read_db(db, E["F"]); b = db.getChip().getBlock(); t = db.getTech(); T = Tech(t, b)
def must(c, *a):
    if not c: sys.exit(" ".join(map(str, ("STOP:",) + a)))
def net(n): x = b.findNet(n); must(x, "no net", n); return x
S = {}   # net -> elements, written once at the end
def els(n):
    if n not in S: S[n] = read(net(n).getWire())
    return S[n]
def edit(x):   # {"net":, "del": [elements], "add": [elements]}; an element to delete is named by its first 4 items and must be there once
    s = els(x["net"]); tup = lambda e: tuple(tuple(v) if isinstance(v, list) else v for v in e)
    for d in x.get("del", []):
        d = tup(d); k = [i for i, e in enumerate(s) if e[:len(d)] == d]; must(len(k) == 1, x["net"], "to delete", d, "found", len(k)); s.pop(k[0])
    s += [tup(e) for e in x.get("add", [])]
def one(x): edit(x); print("edited", x["net"])
for v in j["vias"]: one(v)
for c in j["cells"]:
    i = b.findInst(c["inst"]); must(i and i.getMaster().getName() == c["from"] and list(i.getLocation()) == c["was"], c["inst"], "is not as expected"); m = db.findMaster(c["to"]); must(m and i.swapMaster(m), "cannot swap")
    o = i.getOrient(); st = i.getPlacementStatus(); i.setPlacementStatus("PLACED"); i.setLocation(*c["at"]); i.setPlacementStatus(st); must(list(i.getLocation()) == c["at"] and i.getOrient() == o, "place"); q = i.getBBox()
    for k in b.getInsts():
        if k.getId() == i.getId(): continue
        r = k.getBBox(); must(not (r.xMin() < q.xMax() and r.xMax() > q.xMin() and r.yMin() < q.yMax() and r.yMax() > q.yMin()), c["inst"], "overlaps", k.getName())
    for x in c["wires"]: one(x)
    print(c["inst"], c["from"], "->", m.getName(), "at", i.getLocation(), i.getOrient())
if E["STAGE"] == "all":
    HALF = j["half"]
    for x in j["jumpers"]:
        s = els(x["net"]); h, c, o, L = x["horizontal"], x["at"], x["line"], x["layer"]; lv = T.lv[L]; lo, hi = c - HALF, c + HALF
        k = [i for i, e in enumerate(s) if e[0] == "seg" and e[1] == L and (e[2][1] == e[3][1]) == h and (e[2][1] if h else e[2][0]) == o and min(e[2][0 if h else 1], e[3][0 if h else 1]) < lo and max(e[2][0 if h else 1], e[3][0 if h else 1]) > hi]
        must(len(k) == 1, "jumper", x, "fits", len(k), "wires"); k = k[0]; e = s[k]; q = (lambda v: (v, o)) if h else (lambda v: (o, v)); up = T.nm[lv + 1]; via = f"Via{lv}_{'XX' if h else 'YY'}_so"
        p1, p2 = (q(hi), q(lo)) if e[2] > e[3] else (q(lo), q(hi))
        s[k:k + 1] = [("seg", L, e[2], p1, e[4], None, e[6]), ("seg", L, p2, e[3], None, e[5], e[6])]; s += [("seg", up, q(lo), q(hi), None, None, e[6]), ("via", L, q(lo), via, e[6]), ("via", L, q(hi), via, e[6])]
    print("jumpers", len(j["jumpers"]), "on", len({x["net"] for x in j["jumpers"]}), "nets")
for n, s in S.items(): write(t, net(n).getWire(), s)
print("nets written", len(S)); odb.write_db(db, E["OUT"])
