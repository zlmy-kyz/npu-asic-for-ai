"""Read and write the routed wire of a net, for the repair in place (npu_v0, full run 2).
The detailed router writes every straight piece and every via as a path of its own, without junctions; anything else is refused.
A wire is a list of ("seg", layer, (x, y), (x, y), ext1, ext2), ("via", first layer, (x, y), via name), ("rect", layer, (x, y), (dx1, dy1, dx2, dy2)).
ext: None = the usual half width, else the length the piece goes on past its end. The last item is the rule of the path (the clock has one: same
width, more distance), or None."""
import re, sys
import odb
OP = {0: "PATH", 1: "SHORT", 2: "VWIRE", 3: "JUNCTION", 4: "RULE", 5: "X", 6: "Y", 7: "COLINEAR", 8: "VIA", 9: "TECH_VIA", 10: "ITERM", 11: "BTERM", 12: "OPERAND", 13: "PROPERTY", 14: "RECT"}
D = odb.dbWireDecoder


def read(w, strict=True):   # strict=False: for the metal only, connections to ports are passed over
    rects = []; i = 0; n = w.length() if hasattr(w, "length") else w.count()
    while i < n:
        if OP.get(w.getOpcode(i) & 31) == "RECT": rects.append(tuple(w.getData(i + k) for k in range(4))); i += 4
        else: i += 1
    d = D(); d.begin(w); out = []; pts = None; ly = ru = None; r = iter(rects)
    def flush():
        if pts is None: return
        if len(pts) == 2: out.append(("seg", ly, pts[0][0], pts[1][0], pts[0][1], pts[1][1], ru))
        elif len(pts) != 0 and not done: sys.exit(f"{w.getNet().getName()}: a path with {len(pts)} points")
    done = False
    while True:
        o = d.next()
        if o in (D.PATH, D.END_DECODE):
            flush()
            if o == D.END_DECODE: break
            if d.getWireType() != "ROUTED": sys.exit("wire type " + d.getWireType())
            ly = d.getLayer().getName(); pts = []; done = False; ru = None
        elif o == D.POINT: pts.append((tuple(d.getPoint()), None))
        elif o == D.POINT_EXT: q = d.getPoint_ext(); pts.append(((q[0], q[1]), q[2]))
        elif o == D.TECH_VIA and len(pts) == 1: out.append(("via", ly, pts[0][0], d.getTechVia().getName(), ru)); done = True
        elif o == D.RECT and len(pts) == 1: out.append(("rect", ly, pts[0][0], next(r), ru)); done = True
        elif o == D.RULE and not pts: ru = d.getRule().getNonDefaultRule().getName()
        elif o in (D.BTERM, D.ITERM) and not strict: pass
        else: sys.exit(f"{w.getNet().getName()}: wire operation {o} is not handled")
    if next(r, None) is not None: sys.exit("patches left over")
    return out


def write(t, w, s):
    e = odb.dbWireEncoder(); e.begin(w)
    for x in s:
        if x[-1] is None: e.newPath(t.findLayer(x[1]), "ROUTED")
        else: e.newPath(t.findLayer(x[1]), "ROUTED", w.getNet().getNonDefaultRule().getLayerRule(t.findLayer(x[1])))
        if x[0] == "seg":
            for p, ext in ((x[2], x[4]), (x[3], x[5])): e.addPoint(p[0], p[1]) if ext is None else e.addPoint(p[0], p[1], ext, 0)
        elif x[0] == "via": e.addPoint(*x[2]); e.addTechVia(t.findVia(x[3]))
        else: e.addPoint(*x[2]); e.addRect(*x[3])
    e.end()
    if read(w) != s: sys.exit(f"{w.getNet().getName()}: what was written is not what was meant")


class Tech:
    def __init__(s, t, b):
        s.lv = {l.getName(): l.getRoutingLevel() for l in t.getLayers() if l.getType() == "ROUTING"}; s.nm = {v: k for k, v in s.lv.items()}
        s.wd = {l.getName(): l.getWidth() for l in t.getLayers() if l.getType() == "ROUTING"}; s.t = t; s.vb = {}
        s.ok = {r.getName() for r in [*t.getNonDefaultRules(), *b.getNonDefaultRules()] if all(q is None or q.getWidth() == q.getLayer().getWidth() for q in (r.getLayerRule(l) for l in t.getLayers() if l.getType() == "ROUTING"))}
    def via(s, n):
        if n not in s.vb:
            v = s.t.findVia(n); s.vb[n] = (s.lv[v.getBottomLayer().getName()], [(b.getTechLayer().getName(), b.xMin(), b.yMin(), b.xMax(), b.yMax()) for b in v.getBoxes() if b.getTechLayer().getName() in s.lv])
        return s.vb[n]
    def shapes(s, x):   # drawn metal of one element: [(layer, x1, y1, x2, y2)]
        if x[-1] is not None and x[-1] not in s.ok: sys.exit("rule " + x[-1])
        if x[0] == "seg":
            h = s.wd[x[1]] // 2; (a, b), (c, d) = x[2], x[3]; e, f = (h if x[4] is None else x[4]), (h if x[5] is None else x[5])
            if (a, b) > (c, d): a, b, c, d, e, f = c, d, a, b, f, e
            return [(x[1], a - e, b - h, c + f, b + h)] if b == d else [(x[1], a - h, b - e, a + h, d + f)]
        (a, b) = x[2]
        if x[0] == "rect": return [(x[1], a + x[3][0], b + x[3][1], a + x[3][2], b + x[3][3])]
        return [(l, a + p, b + q, a + r, b + z) for l, p, q, r, z in s.via(x[3])[1]]


def area(rs):   # area of a union of rectangles
    xs = sorted({v for r in rs for v in (r[0], r[2])}); tot = 0
    for a, c in zip(xs, xs[1:]):
        iv = sorted((r[1], r[3]) for r in rs if r[0] <= a and r[2] >= c); y = None; ln = 0
        for p, q in iv:
            if y is None or p > y: ln += q - p; y = q
            elif q > y: ln += q - y; y = q
        tot += ln * (c - a)
    return tot


def touch(a, b): return a[0] == b[0] and a[1] <= b[3] and b[1] <= a[3] and a[2] <= b[4] and b[2] <= a[4]


def pins(n, T):
    """[(name, layer level, boxes, gate area um2, is a diffusion, metal inside the macro um2)]"""
    r = []
    for i in n.getITerms():
        m = i.getMTerm(); am = m.getDefaultAntennaModel(); ga = sum(x[0] for x in am.getGateArea()) if am else 0
        g = [(l.getName(), q.xMin(), q.yMin(), q.xMax(), q.yMax()) for l, q in i.getGeometries() if l.getName() in T.lv]; lo = min(T.lv[x[0]] for x in g)
        own = sum(a for a, l in ((x[0], x[1].getName()) for x in m.getPartialMetalArea() if x[1]) if T.lv.get(l) == lo) if i.getInst().getMaster().isBlock() else 0
        r.append((re.sub(r"\\", "", i.getInst().getName()) + "/" + m.getName(), lo, [x for x in g if T.lv[x[0]] == lo], ga, i.isOutputSignal() or not ga, own))
    return r


def ratios(s, P, T, top=6):
    """{gate: (worst cumulative area ratio, layer)} from the drawn metal; the pins' own metal counts, as in KLayout's deck.
    A gate that is joined to a diffusion leaves the count at that layer (its limit is then 16 times higher or more)."""
    sh = [(k, x) for k, e in enumerate(s) for x in T.shapes(e)]; N = len(sh); par = list(range(N + len(P)))
    def f(a):
        while par[a] != a: par[a] = par[par[a]]; a = par[a]
        return a
    for i in range(N):   # same layer: touching shapes are joined
        pass
    cum = {p[0]: 0. for p in P if p[3] and not p[4]}; out = {k: (0., 0) for k in cum}; done = set(); maxl = max([T.lv[x[0]] for _, x in sh] + [1])
    lv = [T.lv[x[0]] for _, x in sh]; byel = {}
    for i, (k, x) in enumerate(sh): byel.setdefault(k, []).append(i)
    for m in range(1, maxl + 1):
        cur = [i for i in range(N) if lv[i] == m]
        for a in range(len(cur)):
            for c in range(a):
                if touch(sh[cur[a]][1], sh[cur[c]][1]): par[f(cur[a])] = f(cur[c])
        for i in cur:
            for c in byel[sh[i][0]]:
                if lv[c] <= m: par[f(i)] = f(c)
        for j, p in enumerate(P):
            if p[1] == m:
                for i in cur:
                    if any(touch(sh[i][1], b) for b in p[2]): par[f(i)] = f(N + j)
        g = {}; dif = set(); ar = {}
        for j, p in enumerate(P):
            r = f(N + j); g[r] = g.get(r, 0) + p[3]
            if p[4]: dif.add(r)
            if p[1] == m:
                b = p[2] if p[5] == 0 else []; ar.setdefault(r, []).extend(x[1:] for x in b)
                if p[5]: ar.setdefault(("own", r), []).append(p[5])
        for i in cur: ar.setdefault(f(i), []).append(sh[i][1][1:])
        for j, p in enumerate(P):
            if p[0] not in cum or p[0] in done: continue
            r = f(N + j)
            if r in dif: done.add(p[0]); continue
            cum[p[0]] += (area(ar.get(r, [])) / 1e6 + sum(ar.get(("own", r), []))) / g[r]
            if cum[p[0]] > out[p[0]][0]: out[p[0]] = (cum[p[0]], m)
    return out
