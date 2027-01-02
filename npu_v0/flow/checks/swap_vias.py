# F=<routed odb> OUT=<new odb> SWAP="net x y old_via new_via;..." (x, y in um) openroad -exit -no_init -no_splash -python swap_vias.py
# Replaces single vias of routed nets, and nothing else: the wire of the net is read, written again with the other via, read back and compared.
import os, sys, odb
D = odb.dbWireDecoder
def read(w):
    d = D(); d.begin(w); s = []
    while True:
        o = d.next()
        if o == D.END_DECODE: return s
        if o == D.PATH: s.append(["PATH", d.getLayer().getName(), d.getWireType()])
        elif o == D.JUNCTION: s.append(["JUNCTION", d.getLayer().getName(), d.getWireType(), d.getJunctionValue()])
        elif o == D.SHORT: s.append(["SHORT", d.getLayer().getName(), d.getWireType(), d.getJunctionValue()])
        elif o == D.VWIRE: s.append(["VWIRE", d.getLayer().getName(), d.getWireType(), d.getJunctionValue()])
        elif o == D.POINT: s.append(["POINT", tuple(d.getPoint()), d.getProperty(), d.getJunctionId()])
        elif o == D.POINT_EXT: s.append(["EXT", tuple(d.getPoint_ext()), d.getProperty(), d.getJunctionId()])
        elif o == D.TECH_VIA: s.append(["VIA", d.getTechVia().getName(), d.getJunctionId()])
        elif o == D.RECT: sys.exit("a wire with a patch is not handled")
        elif o == D.ITERM: s.append(["ITERM", d.getITerm().getId()])
        elif o == D.BTERM: s.append(["BTERM", d.getBTerm().getId()])
        else: sys.exit(f"wire operation {o} is not handled")
def write(b, t, w, s):
    e = odb.dbWireEncoder(); e.begin(w); j = {}
    for x in s:
        k = x[0]
        if k == "PATH": e.newPath(t.findLayer(x[1]), x[2])
        elif k == "JUNCTION": e.newPath(j[x[3]], x[2])
        elif k == "SHORT": e.newPathShort(j[x[3]], t.findLayer(x[1]), x[2])
        elif k == "VWIRE": e.newPathVirtualWire(j[x[3]], t.findLayer(x[1]), x[2])
        elif k == "POINT": j[x[3]] = point(e, x)
        elif k == "EXT": j[x[3]] = e.addPoint(x[1][0], x[1][1], x[1][2], x[2])
        elif k == "VIA": j[x[2]] = e.addTechVia(t.findVia(x[1]))
        elif k == "ITERM": e.addITerm(odb.dbITerm.getITerm(b, x[1]))
        elif k == "BTERM": e.addBTerm(odb.dbBTerm.getBTerm(b, x[1]))
    e.end()
def point(e, x):  # with a third number Python picks the overload that takes an extension
    if x[2]: sys.exit("a point with a property is not handled")
    return e.addPoint(x[1][0], x[1][1])
def plain(s): return [list(x) for x in s]
if __name__ == "__main__":
    db = odb.dbDatabase.create(); odb.read_db(db, os.environ["F"]); b = db.getChip().getBlock(); t = db.getTech(); u = b.getDbUnitsPerMicron(); n = 0
    for c in filter(None, (x.strip() for x in os.environ["SWAP"].split(";"))):
        name, x, y, old, new = c.split(); at = (round(float(x) * u), round(float(y) * u)); w = b.findNet(name).getWire(); s = read(w)
        keep = plain(s); write(b, t, w, s)
        if plain(read(w)) != keep: sys.exit(f"{name}: writing the wire back unchanged does not give the same wire")
        p, hit = None, []
        for i, q in enumerate(s):
            if q[0] in ("POINT", "EXT"): p = q[1][:2]
            elif q[0] == "VIA" and q[1] == old and tuple(p) == at: hit.append(i)
        if len(hit) != 1 or not t.findVia(new): sys.exit(f"{name}: {len(hit)} vias {old} at {at}, or no via {new}")
        s[hit[0]][1] = new; write(b, t, w, s); want = plain(s)
        if plain(read(w)) != want: sys.exit(f"{name}: the new wire is not the wanted one")
        n += 1; print("swapped", c)
    odb.write_db(b.getDataBase() if hasattr(b, "getDataBase") else db, os.environ["OUT"]); print("vias swapped:", n)
