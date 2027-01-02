# F=<routed odb> RPT=<check_antennas report at the strict limit> OUT=<json> openroad -exit -no_init -no_splash -python jumper_spots.py     (read only)
# For every gate over the antenna limit: is there a place where the long wire can be cut close to the gate and taken over the
# cut one layer up (a jumper), with nothing in the way? Areas are wire length x width, as a first estimate only.
import collections, json, os, re, odb
db = odb.dbDatabase.create(); odb.read_db(db, os.environ["F"]); b = db.getChip().getBlock(); T = db.getTech(); D = odb.dbWireDecoder
LY = {l.getName(): l.getRoutingLevel() for l in T.getLayers() if l.getType() == "ROUTING"}; NM = {v: k for k, v in LY.items()}
HOP, GAP, KEEP = 1000, 250, 250   # length of the piece above, cut below, distance to anything else (nm)
bad = {}; net = pin = ly = None; cum = 0
for l in open(os.environ["RPT"]):
    s = l.strip()
    if s.startswith("Net:"): net = s[4:].strip()
    elif s.startswith("Pin:"): pin = s[4:].split("(")[0].strip()
    elif s.startswith("Layer:"): ly = s[6:].strip()
    elif s.startswith("Cumulative area ratio"): cum = float(s.split()[-1])
    elif "VIOLATED" in s and ly in LY: bad.setdefault((net, pin), (LY[ly], cum * .95))
def route(n):
    d = D(); d.begin(n.getWire()); k = p = None; seg = []; via = []
    while True:
        o = d.next()
        if o == D.END_DECODE: return seg, via
        if o in (D.PATH, D.JUNCTION, D.SHORT, D.VWIRE): k = LY[d.getLayer().getName()]; p = None
        elif o in (D.POINT, D.POINT_EXT):
            q = tuple((d.getPoint() if o == D.POINT else d.getPoint_ext())[:2])
            if p and p != q: seg.append((k, min(p, q), max(p, q)))
            p = q
        elif o == D.TECH_VIA:
            v = d.getTechVia(); a, c = LY[v.getBottomLayer().getName()], LY[v.getTopLayer().getName()]; via.append((a, p)); k = c if k == a else a
def MA(m): return [(x[0], x[1].getName()) for x in m.getPartialMetalArea() if x[1]]   # metal of the pin inside its cell, by layer (LEF)
class U(dict):
    def f(s, x):
        s.setdefault(x, x)
        while s[x] != x: x = s[x]
        return x
    def j(s, a, c): s[s.f(a)] = s.f(c)
def on(pt, s): return s[1][0] <= pt[0] <= s[2][0] and s[1][1] <= pt[1] <= s[2][1]
def ratio(seg, via, pins, L, inner=True):   # cumulative ratio of every gate up to layer L; None = joined to a diffusion
    res = {i: 0. for i, *_ in pins}
    for m in range(1, L + 1):
        u = U(); S = [s for s in seg if s[0] <= m]; V = [v for v in via if v[0] < m]
        for i, s in enumerate(S):
            u.f(("s", i))
            for j in range(i):
                t = S[j]
                if t[0] == s[0] and (on(s[1], t) or on(s[2], t) or on(t[1], s) or on(t[2], s)): u.j(("s", i), ("s", j))
        for i, (a, p) in enumerate(V):
            for j, s in enumerate(S):
                if s[0] in (a, a + 1) and on(p, s): u.j(("v", i), ("s", j))
            for j in range(i):
                if V[j][1] == p and abs(V[j][0] - a) <= 1: u.j(("v", i), ("v", j))
        g = collections.defaultdict(float); diff = set(); area = collections.defaultdict(float); at = {}
        for i, box, ga, df, pl, own in pins:   # pl: the layer of the pin. SRAM pins are on Metal2, the cells' on Metal1
            r = None
            if m >= pl:
                for j, (a, p) in enumerate(V):
                    if pl in (a, a + 1) and box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]: r = u.f(("v", j)); break
                if r is None:
                    for j, s in enumerate(S):
                        if s[0] == pl and s[1][0] - 100 <= box[2] and s[2][0] + 100 >= box[0] and s[1][1] - 100 <= box[3] and s[2][1] + 100 >= box[1]: r = u.f(("s", j)); break
            if r is None: r = ("p", i)
            at[i] = r; g[r] += ga
            if df: diff.add(r)
            if m == pl and inner: area[r] += own   # OpenROAD leaves this metal out, KLayout counts it
        for j, s in enumerate(S):
            if s[0] == m: area[u.f(("s", j))] += (s[2][0] - s[1][0] + s[2][1] - s[1][1]) / 1e3 * W[m]
        for i, box, ga, df, pl, own in pins:
            if at[i] in diff: res[i] = None
            elif res[i] is not None and ga: res[i] += area[at[i]] / g[at[i]]
    return res
W = {LY[l.getName()]: l.getWidth() / 1e3 for l in T.getLayers() if l.getType() == "ROUTING"}
full = {}; jobs = []; stat = collections.Counter(); byname = {re.sub(r"\\", "", i.getName()): i for i in b.getInsts()}
for (nn, pp), (L, rep) in bad.items():
    n = b.findNet(nn) or b.findNet(nn.replace("[", "\\[").replace("]", "\\]")); seg, via = route(n); pins = []
    for t in n.getITerms():
        m = t.getMTerm(); q = t.getBBox(); am = m.getDefaultAntennaModel(); ga = sum(x[0] for x in am.getGateArea()) if am and am.getGateArea() else 0
        pl = min(LY[l.getName()] for l, r in t.getGeometries() if l.getName() in LY); own = sum(a for a, l in MA(m) if l == NM[pl]) if t.getInst().getMaster().isBlock() else 0   # metal inside the macro
        pins.append((re.sub(r"\\", "", t.getInst().getName()) + "/" + m.getName(), (q.xMin(), q.yMin(), q.xMax(), q.yMax()), ga, t.isOutputSignal() or not ga, pl, own))
    key = re.sub(r"\\", "", pp); mine = ratio(seg, via, pins, L, False).get(key); jobs.append((nn, key, L, rep, mine, seg, via, pins)); full[key] = ratio(seg, via, pins, L).get(key)
json.dump([(j[0], j[1], j[2], j[3], j[4]) for j in jobs], open(os.environ["OUT"], "w"))
print("gates", len(jobs), "my ratio / reported:", sorted(round(j[4] / j[3], 3) if j[4] else 0 for j in jobs)[::12])
for j in jobs:
    if j[4] is None or not .97 < j[4] / j[3] < 1.03 or "u_macro" in j[1]: print("  ", j[1], "reported", round(j[3], 1), "mine", j[4] and round(j[4], 1), "ratio", j[4] and round(j[4] / j[3], 3), "with the metal inside the macro", full[j[1]] and round(full[j[1]], 1))
# places: every 210 nm along the wires of the failing layer
cand = []; grid = collections.defaultdict(list)
for k, (nn, key, L, rep, mine, seg, via, pins) in enumerate(jobs):
    for s in seg:
        if s[0] != L: continue
        h = s[1][1] == s[2][1]; a, c = (s[1][0], s[2][0]) if h else (s[1][1], s[2][1])
        for x in range(a + HOP // 2 + 300, c - HOP // 2 - 300, 420):
            y = s[1][1] if h else s[1][0]; w = HOP // 2 + KEEP; q = (x - w, y - 100 - KEEP, x + w, y + 100 + KEEP) if h else (y - 100 - KEEP, x - w, y + 100 + KEEP, x + w)
            cand.append([k, s, x, h, q, True])
            for gx in range(q[0] // 10000, q[2] // 10000 + 1):
                for gy in range(q[1] // 10000, q[3] // 10000 + 1): grid[L + 1, gx, gy].append(len(cand) - 1)
print("places to look at", len(cand))
VB = {}
def block(l, r):
    if not isinstance(r, tuple): r = (r.xMin(), r.yMin(), r.xMax(), r.yMax())
    k = LY.get(l)
    if not k: return
    for gx in range(r[0] // 10000, r[2] // 10000 + 1):
        for gy in range(r[1] // 10000, r[3] // 10000 + 1):
            for i in grid.get((k, gx, gy), ()):
                q = cand[i][4]
                if r[0] < q[2] and r[2] > q[0] and r[1] < q[3] and r[3] > q[1]: cand[i][5] = False
for n in b.getNets():
    for w in n.getSWires():
        for x in w.getWires():
            if x.isVia():
                v = x.getTechVia() or x.getBlockVia(); p = x.getViaXY()
                for y in v.getBoxes():
                    if y.getTechLayer().getName() in LY: block(y.getTechLayer().getName(), odb.Rect(y.xMin() + p[0], y.yMin() + p[1], y.xMax() + p[0], y.yMax() + p[1]))
            else: block(x.getTechLayer().getName(), odb.Rect(x.xMin(), x.yMin(), x.xMax(), x.yMax()))
    if not n.getWire(): continue
    d = D(); d.begin(n.getWire()); k = p = None
    while True:
        o = d.next()
        if o == D.END_DECODE: break
        if o in (D.PATH, D.JUNCTION, D.SHORT, D.VWIRE): k = d.getLayer().getName(); p = None
        elif o in (D.POINT, D.POINT_EXT):
            q = d.getPoint() if o == D.POINT else d.getPoint_ext()
            if p and LY[k] > 2: block(k, (min(p[0], q[0]) - 100, min(p[1], q[1]) - 100, max(p[0], q[0]) + 100, max(p[1], q[1]) + 100))
            p = q
        elif o == D.TECH_VIA:
            v = d.getTechVia(); vn = v.getName()
            if vn not in VB: VB[vn] = [(y.getTechLayer().getName(), y.xMin(), y.yMin(), y.xMax(), y.yMax()) for y in v.getBoxes() if y.getTechLayer().getName() in LY]
            for l, x0, y0, x1, y1 in VB[vn]:
                if LY[l] > 2: block(l, (p[0] + x0, p[1] + y0, p[0] + x1, p[1] + y1))
            k = v.getTopLayer().getName() if v.getBottomLayer().getName() == k else v.getBottomLayer().getName()
for i in b.getInsts():
    m = i.getMaster()
    if m.isBlock():
        q = i.getBBox()   # the SRAMs use Metal1 to Metal4: nothing of these layers over them
        for l in ("Metal1", "Metal2", "Metal3", "Metal4"): block(l, (q.xMin(), q.yMin(), q.xMax(), q.yMax()))
free = collections.defaultdict(list)
for c in cand:
    if c[5]: free[c[0]].append(c)
ok = 0; worst = []; out = []
for k, (nn, key, L, rep, mine, seg, via, pins) in enumerate(jobs):
    best = None
    for _, s, x, h, q, _ in sorted(free[k], key=lambda c: 0):
        p1, p2 = ((x - GAP // 2, s[1][1]), (x + GAP // 2, s[1][1])) if h else ((s[1][0], x - GAP // 2), (s[1][0], x + GAP // 2))
        ns = [t for t in seg if t is not s] + [(s[0], s[1], p1), (s[0], p2, s[2])]; r = ratio(ns, via, pins, L); v = [z for z in r.values() if z is not None]
        v = max(v) if v else 0
        if best is None or v < best[0]: best = (v, s[0], x, s[1], s[2])
        if v < 60: break
    out.append((nn, key, L, rep, best)); ok += best is not None and best[0] <= 150; worst.append(round(best[0]) if best else -1)
json.dump(out, open(os.environ["OUT"], "w"), indent=0); print("one jumper is enough for", ok, "of", len(jobs), "; the others:", [(o[0], o[1], o[2], round(o[3]), o[4] and round(o[4][0])) for o in out if not (o[4] and o[4][0] <= 150)])
