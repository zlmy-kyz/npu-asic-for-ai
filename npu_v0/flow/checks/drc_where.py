# F=<routed odb> DRC=<router's .drc report> openroad -exit -no_init -no_splash -python drc_where.py
# For every violation: the cells and pins at that place, and the vias of the net near it (read only).
import os, re, odb
db = odb.dbDatabase.create(); odb.read_db(db, os.environ["F"]); b = db.getChip().getBlock(); u = b.getDbUnitsPerMicron()
vio = []; cur = {}
for l in open(os.environ["DRC"]):
    l = l.strip()
    if l.startswith("violation type:"): cur = {"type": l[15:].strip(), "srcs": ""}
    elif l.startswith("srcs:"): cur["srcs"] += l[5:]
    elif l.startswith("bbox"):
        v = [float(x) for x in re.findall(r"-?\d+\.\d+", l)]; cur["box"] = v[:4]; cur["layer"] = l.split()[-1]; vio.append(cur)
def near(r, x, m): return r[0] - m <= x[2] and x[0] <= r[2] + m and r[1] - m <= x[3] and x[1] <= r[3] + m
cells = [(i, i.getBBox()) for i in b.getInsts()]
for v in vio:
    X = [round(t * u) for t in v["box"]]; print("==", v["type"], v["layer"], v["box"], v["srcs"])
    for i, q in cells:
        if not near((q.xMin(), q.yMin(), q.xMax(), q.yMax()), X, 300): continue
        print("  cell", i.getName(), i.getMaster().getName(), i.getOrient(), q.xMin() / u, q.yMin() / u, q.xMax() / u)
        for t in i.getITerms():
            if not t.getNet() or t.getSigType() in ("POWER", "GROUND"): continue
            for ly, r in t.getGeometries():
                if near((r.xMin(), r.yMin(), r.xMax(), r.yMax()), X, 400): print("     pin", t.getMTerm().getName(), t.getNet().getName(), ly.getName(), r.xMin() / u, r.yMin() / u, r.xMax() / u, r.yMax() / u)
    for name in set(re.findall(r"net:(\S+)", v["srcs"])):
        n = b.findNet(name)
        if not n or not n.getWire(): continue
        d = odb.dbWireDecoder(); d.begin(n.getWire()); p = None
        while True:
            o = d.next()
            if o == odb.dbWireDecoder.END_DECODE: break
            if o in (odb.dbWireDecoder.POINT, odb.dbWireDecoder.POINT_EXT): p = d.getPoint()
            elif o == odb.dbWireDecoder.TECH_VIA and near((p[0], p[1], p[0], p[1]), X, 900): print("     via", name, d.getTechVia().getName(), p[0] / u, p[1] / u)
