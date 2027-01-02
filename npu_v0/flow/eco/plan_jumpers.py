# F=<odb after edit_cells_vias> LISTS=<files with "net<TAB>gate" that must be treated, optional> OUT=<json> [LIMIT=175] [GOAL=150]
#   openroad -exit -no_init -no_splash -python plan_jumpers.py         (read only)
# Finds the gates over the antenna limit (own count, drawn metal, the metal inside the SRAM pins included) and for each of them
# places where the wire can be cut near the gate and led over the cut on the next layer. Nothing may be nearer than KEEP to the new metal.
import collections, json, os, sys
import odb
sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[0])) if sys.argv and sys.argv[0].endswith(".py") else "/work/npu_v0/flow/eco")
from wires import *
LIMIT, GOAL = float(os.environ.get("LIMIT", 175)), float(os.environ.get("GOAL", 150)); HALF, KEEP, STUB, STEP = 355, 250, 900, 210
db = odb.dbDatabase.create(); odb.read_db(db, os.environ["F"]); b = db.getChip().getBlock(); t = db.getTech(); T = Tech(t, b); clean = lambda s: re.sub(r"\\", "", s)
must = {tuple(l.rstrip("\n").split("\t")) for f in os.environ.get("LISTS", "").split() for l in open(f) if l.strip()}; mnet = {n for n, _ in must}
jobs = {}; nets = [n for n in b.getNets() if n.getWire() and n.getSigType() in ("SIGNAL", "CLOCK")]; looked = 0
for n in nets:
    if n.getWire().getLength() * .2 / 1000 / .1 < LIMIT and clean(n.getName()) not in mnet: continue   # the smallest gate is above 0.1 um2
    P = pins(n, T); gmin = min([p[3] for p in P if p[3] and not p[4]] or [0])
    if not gmin: continue
    s = read(n.getWire(), False); looked += 1; r = ratios(s, P, T); hot = {g: v for g, v in r.items() if v[0] > LIMIT or (clean(n.getName()), g) in must}
    if hot: jobs[n.getName()] = {"net": n, "s": s, "P": P, "hot": hot, "r": r}
found = {(clean(k), g) for k, j in jobs.items() for g in j["hot"]}
print("nets looked at", looked, "nets to treat", len(jobs), "gates", len(found), "over 190:", sum(v[0] > 190 for j in jobs.values() for v in j["hot"].values()), "over 200:", sum(v[0] > 200 for j in jobs.values() for v in j["hot"].values()), "on the lists but not found:", sorted(must - found)[:10])


def cuts(j, lv):   # every place on the wires of one layer: (element, centre along the wire)
    out = []
    for k, e in enumerate(j["s"]):
        if e[0] != "seg" or T.lv[e[1]] != lv: continue
        h = e[2][1] == e[3][1]; a, c = sorted((e[2][0], e[3][0]) if h else (e[2][1], e[3][1])); o = e[2][1] if h else e[2][0]
        sp = []   # where another element of the net meets this piece: no cut there
        for i, x in enumerate(j["s"]):
            if i == k: continue
            for z in T.shapes(x):
                if z[0] == e[1] and touch(z, T.shapes(e)[0]): sp.append((z[1], z[3]) if h else (z[2], z[4]))
        for p in j["P"]:
            for z in p[2]:
                if z[0] == e[1] and touch(z, T.shapes(e)[0]): sp.append((z[1], z[3]) if h else (z[2], z[4]))
        x = a + STUB
        while x <= c - STUB:
            if all(hi < x - HALF - 145 or lo > x + HALF + 145 for lo, hi in sp): out.append((k, x, h, o))
            x += STEP
    return out


def hop(s, c):   # the wire with one jumper: list of elements
    k, x, h, o = c; e = s[k]; up = T.nm[T.lv[e[1]] + 1]; q = (lambda v: (v, o)) if h else (lambda v: (o, v)); rev = (e[2] > e[3]); lo, hi = x - HALF, x + HALF
    p1, p2 = (q(hi), q(lo)) if rev else (q(lo), q(hi)); via = f"Via{T.lv[e[1]]}_{'XX' if h else 'YY'}_so"
    return s[:k] + [("seg", e[1], e[2], p1, e[4], None, e[6]), ("seg", e[1], p2, e[3], None, e[5], e[6])] + s[k + 1:] + [("seg", up, q(lo), q(hi), None, None, e[6]), ("via", e[1], q(lo), via, e[6]), ("via", e[1], q(hi), via, e[6])]


# places that are free: collected first, then all metal of the chip is held against them
grid = collections.defaultdict(list); W = []
def add(name, lv):
    for c in cuts(jobs[name], lv):
        k, x, h, o = c; w = HALF + 145 + KEEP; v = 100 + KEEP; z = (x - w, o - v, x + w, o + v) if h else (o - v, x - w, o + v, x + w); W.append([name, c, z, lv + 1, True])
        for gx in range(z[0] // 8000, z[2] // 8000 + 1):
            for gy in range(z[1] // 8000, z[3] // 8000 + 1): grid[lv + 1, gx, gy].append(len(W) - 1)
for name, j in jobs.items():
    for lv in {v[1] for v in j["hot"].values()} | {m for v in j["hot"].values() for m in range(2, v[1]) }: lv <= 4 and add(name, lv)
def block(l, x1, y1, x2, y2):
    lv = T.lv.get(l)
    if not lv or lv < 3: return
    for gx in range(x1 // 8000, x2 // 8000 + 1):
        for gy in range(y1 // 8000, y2 // 8000 + 1):
            for i in grid.get((lv, gx, gy), ()):
                z = W[i][2]
                if x1 < z[2] and x2 > z[0] and y1 < z[3] and y2 > z[1]: W[i][4] = False
for n in b.getNets():
    for w in n.getSWires():
        for x in w.getWires():
            if x.isVia():
                v = x.getTechVia() or x.getBlockVia(); p = x.getViaXY()
                for y in v.getBoxes(): block(y.getTechLayer().getName(), y.xMin() + p[0], y.yMin() + p[1], y.xMax() + p[0], y.yMax() + p[1])
            else: block(x.getTechLayer().getName(), x.xMin(), x.yMin(), x.xMax(), x.yMax())
for n in nets:
    for e in (jobs[n.getName()]["s"] if n.getName() in jobs else read(n.getWire(), False)):
        for z in T.shapes(e): block(*z)
for i in b.getInsts():
    if i.getMaster().isBlock():
        q = i.getBBox()
        for l in ("Metal3", "Metal4"): block(l, q.xMin(), q.yMin(), q.xMax(), q.yMax())   # the SRAMs use Metal1 to Metal4
free = collections.defaultdict(list)
for w in W:
    if w[4]: free[w[0], w[3] - 1].append(w)
print("places looked at", len(W), "free", sum(len(v) for v in free.values()))

plan = []; left = []; used = []
def worst(r): return max([v[0] for v in r.values()] or [0])
for name, j in jobs.items():
    s, P, r = j["s"], j["P"], j["r"]; mine = []; top = (worst(r), 0)
    for turn in range(6):
        bad = sorted(((v[0], g, v[1]) for g, v in r.items() if v[0] > GOAL), reverse=True)
        if not bad: break
        _, g, lv = bad[0]; box = next(p[2][0] for p in P if p[0] == g); best = None; cand = []
        for m in range(lv, 1, -1):
            for w in free.get((name, m), ()):
                k0, x, h, o = w[1]
                # the element numbers change with every cut: find the piece again by its place
                for k, e in enumerate(s):
                    if e[0] == "seg" and T.lv[e[1]] == m and (e[2][1] == e[3][1]) == h and (e[2][1] if h else e[2][0]) == o:
                        a, c = sorted((e[2][0], e[3][0]) if h else (e[2][1], e[3][1]))
                        if a + STUB <= x <= c - STUB and not any(u[3] == w[3] and u[2][0] < w[2][2] and u[2][2] > w[2][0] and u[2][1] < w[2][3] and u[2][3] > w[2][1] for u in used):
                            px, py = (x, o) if h else (o, x); cand.append((abs(px - box[1]) + abs(py - box[2]), m, (k, x, h, o), w))
        cand.sort(key=lambda c: (c[0], c[1])); near = cand[:25] + cand[25:200:8] + cand[200::40]
        for c in near:
            ns = hop(s, c[2]); nr = ratios(ns, P, T); q = (worst(nr), nr[g][0])
            if best is None or q < best[0]: best = (q, ns, nr, c)
            if q[0] <= 110: break
        if best is None or best[0] >= (worst(r), r[g][0]):   # no cut helps at once: two gates share the wire, free this one and go on with the other
            best = None
            for c in near:
                ns = hop(s, c[2]); nr = ratios(ns, P, T); q = (nr[g][0], worst(nr))
                if best is None or q < best[0]: best = (q, ns, nr, c)
            if best is None or best[0][0] >= r[g][0]: break
        s, r = best[1], best[2]; c = best[3]; used.append(c[3]); mine.append({"net": name, "layer": T.nm[c[1]], "horizontal": c[2][2], "at": c[2][1], "line": c[2][3]})
        if worst(r) < top[0]: top = (worst(r), len(mine))
    for c in used[len(used) - len(mine) + top[1]:]: used.remove(c)
    del mine[top[1]:]; plan += mine; w0, w1 = worst(j["r"]), top[0]; j["after"] = w1
    if w1 > GOAL: left.append((name, round(w0), round(w1), len(mine)))
json.dump({"jumpers": plan, "gates": [[clean(k), g, round(v[0], 1), v[1]] for k, j in jobs.items() for g, v in j["hot"].items()], "left": left}, open(os.environ["OUT"], "w"), indent=0)
print("jumpers", len(plan), "nets with one", sum(1 for v in collections.Counter(p["net"] for p in plan).values() if v == 1), "nets with more", sum(1 for v in collections.Counter(p["net"] for p in plan).values() if v > 1)); print("still over", GOAL, ":", left)
