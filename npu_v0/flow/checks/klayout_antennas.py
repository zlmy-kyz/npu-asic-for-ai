# F=<odb> DBS="<antenna .lyrdb> ..." OUT=<list>      openroad -exit -no_init -no_splash -python klayout_antennas.py
# Finds the cell, net and pin behind every hit of KLayout's antenna deck. The deck marks the gate's poly, a cell has several: of the
# cell's inputs the one whose own count (eco/wires.py) is over 150 at the layer of the rule or below is meant. Writes "net<TAB>instance/pin".
import collections, os, re, sys
import xml.etree.ElementTree as ET
import odb
sys.path.insert(0, "/work/npu_v0/flow/eco")
from wires import *
E = os.environ; db = odb.dbDatabase.create(); odb.read_db(db, E["F"]); b = db.getChip().getBlock(); T = Tech(db.getTech(), b); cl = lambda s: s.replace("\\", "")
hits = []
for p in E["DBS"].split():
    for i in ET.parse(p).getroot().iter("item"):
        v = i.find("values/value").text; n = [float(x) for x in re.findall(r"-?\d+\.?\d*", v.split(":", 1)[1])]
        hits.append((i.find("category").text.strip("'"), int(1000 * (min(n[::2]) + max(n[::2])) / 2), int(1000 * (min(n[1::2]) + max(n[1::2])) / 2)))
print("hits", len(hits), dict(collections.Counter(h[0] for h in hits)))
G = collections.defaultdict(list)
for i in b.getInsts():
    q = i.getBBox()
    for x in range(q.xMin() // 20000, q.xMax() // 20000 + 1):
        for y in range(q.yMin() // 20000, q.yMax() // 20000 + 1): G[x, y].append((q.xMin(), q.yMin(), q.xMax(), q.yMax(), i))
out = {}; lost = []; memo = {}; out_sig = []
for r, x, y in hits:
    c = [q[4] for q in G[x // 20000, y // 20000] if q[0] <= x < q[2] and q[1] <= y < q[3]]; best = []
    for i in c:
        for it in i.getITerms():
            n = it.getNet()
            if not n or not n.getWire() or n.getSigType() not in ("SIGNAL", "CLOCK"): continue
            if n.getName() not in memo: memo[n.getName()] = ratios(read(n.getWire(), False), pins(n, T), T)
            g = cl(i.getName()) + "/" + it.getMTerm().getName(); v = memo[n.getName()].get(g)
            if v: best.append((v[0], cl(n.getName()), g))
    best.sort(reverse=True)
    if best and best[0][0] > 150:
        for v, n, g in best:
            if v > 150: out[n, g] = (round(v, 1), r)
    else: lost.append((r, x, y, [i.getName() for i in c], best[:2]))
open(E["OUT"], "w").write("".join(f"{n}\t{g}\n" for n, g in out)); print("gates", len(out), "lowest own count", min([v[0] for v in out.values()] or [0]), "hits without a gate", len(lost), lost[:10])
