"""Routes for a few nets, see route_procs.tcl: usage mend_routes.py GRID NETS OUT BASE_GUIDES NOW_GUIDES [SHORTER]
Shortest path from each pin that is not on the net's route to that route. A pin is in every routing cell that its box touches.
A via costs as much as 4 cells. OUT gets the added guides only. Stops with an error if a pin cannot be reached without overflow.
With SHORTER (um): a new route from nothing for each net, taken only if it is at least that much shorter than the old one.
Free tracks: capacity - (usage - wires of BASE_GUIDES + wires of NOW_GUIDES); GRID holds usage and capacity as the router left them
when it wrote BASE_GUIDES (checked in scripts/recount_overflow.py)."""
import heapq, sys
L = ["Metal1", "Metal2", "Metal3", "Metal4", "Metal5", "TopMetal1"]; VERT = {1, 3, 5}; free = {}; C = 6300
for l in open(sys.argv[1]):
    a = l.split(); v = list(map(float, a[2:])); free[L.index(a[0]), int(a[1])] = [c - u for u, c in zip(v[::2], v[1::2])]
NX, NY = len(free[1, 0]), max(y for _, y in free) + 1
def count(file, sign):
    seen = set()
    def done():
        for m, x, y in seen: free[m, y][x] += sign
        seen.clear()
    for l in open(file):
        p = l.split()
        if len(p) != 5: done(); continue
        x0, y0, x1, y1 = (int(v) // C for v in p[:4]); m = L.index(p[4])
        if m and (x1 - x0 > 1 or y1 - y0 > 1): seen.update((m, x, y) for x in range(x0, x1 - (x1 - x0 > 1)) for y in range(y0, y1 - (y1 - y0 > 1)))
    done()
count(sys.argv[4], 1); count(sys.argv[5], -1)
room = lambda l, x, y: free[l, y][x]  # the border between this cell and the next one
cells = lambda l, x0, y0, x1, y1: [(l, x, y) for x in range(min(x0 // C, NX - 1), min(x1 // C, NX - 1) + 1) for y in range(min(y0 // C, NY - 1), min(y1 // C, NY - 1) + 1)]
def steps(l, x, y):
    if l in VERT: s = [(x, y - 1, y - 1 >= 0 and room(l, x, y - 1)), (x, y + 1, y + 1 < NY and room(l, x, y))]
    else: s = [(x - 1, y, x - 1 >= 0 and room(l, x - 1, y)), (x + 1, y, x + 1 < NX and room(l, x, y))]
    return [(l, a, b, 1) for a, b, r in s if r >= 1]
def path(pin, tree):
    x0, x1 = min(c[1] for c in tree), max(c[1] for c in tree); y0, y1 = min(c[2] for c in tree), max(c[2] for c in tree)
    far = lambda x, y: max(x0 - x, 0, x - x1) + max(y0 - y, 0, y - y1)  # never more than what is left, so the path is the shortest
    D = {pin: 0}; P = {}; q = [(far(*pin[1:]), 0, pin)]
    while q:
        _, d, c = heapq.heappop(q); l, x, y = c
        if c in tree:
            p = [c]
            while p[-1] in P: p.append(P[p[-1]])
            return p
        if d > D[c]: continue
        N = [(k, x, y, 4) for k in (l - 1, l + 1) if 0 <= k < len(L)]
        if l: N += steps(l, x, y)
        for k, a, b, w in N:
            if d + w < D.get((k, a, b), 1 << 30): D[k, a, b] = d + w; P[k, a, b] = c; heapq.heappush(q, (d + w + far(a, b), d + w, (k, a, b)))
nets = []; own = {}; length = {}; clock = set(); SHORTER = max(1, int(float(sys.argv[6]) * 1000 / C)) if len(sys.argv) > 6 else 0
for l in open(sys.argv[2]):
    p = l.split()
    if p[0] in "NK":
        q = p[2:]; pins = [c for i in range(0, len(q), 5) for c in cells(L.index(q[i]), *map(int, q[i + 1:i + 5]))]
        nets.append((p[1], pins, set())); length[p[1]] = 0; own[p[1]] = set(); p[0] == "K" and clock.add(p[1])
    else:
        k, m = L.index(p[1]), L.index(p[2]); x0, y0, x1, y1 = (int(v) // C for v in p[3:]); length[nets[-1][0]] += max(x1 - x0, y1 - y0) - 1
        if k == m and k: own[nets[-1][0]].update((k, x, y) for x in range(x0, x1 - (x1 - x0 > 1)) for y in range(y0, y1 - (y1 - y0 > 1)) if x1 - x0 > 1 or y1 - y0 > 1)
        if not SHORTER: nets[-1][2].update((z, x, y) for z in {k, m} for x in range(x0, x1) for y in range(y0, y1))
nets.sort(key=lambda n: n[0] not in clock)  # the clock first
mended = added = longest = 0; failed = []
with open(sys.argv[3], "w") as out:
    for name, pins, tree in nets:
        if SHORTER:  # its old route makes room
            for l, x, y in own[name]: free[l, y][x] += 1
        fresh = not tree
        if fresh and pins: tree.add(pins[0])
        edges = []; todo = set(pins) - tree
        while todo:
            p = path(min(todo, key=lambda t: min(abs(t[1] - c[1]) + abs(t[2] - c[2]) for c in tree)), tree)
            if p is None: failed.append(name); break
            edges += list(zip(p, p[1:])); tree.update(p); todo -= tree
        if fresh and not edges and pins:  # all pins in one routing cell still need a guide
            l, x, y = pins[0]; edges = [((l, x, y), (l + 1, x, y))]
        if not edges: continue
        if SHORTER:
            n = sum(a[0] == b[0] for a, b in edges)
            if (failed and failed[-1] == name) or n > length[name] - SHORTER: sys.exit(f"[ERROR] {name}: no shorter way than {length[name] * C / 1000:.0f} um")
            print(f"[INFO] {name}: {length[name] * C / 1000:.0f} -> {n * C / 1000:.0f} um")
        for l, x, y in {min(e) for e in edges if e[0][0] == e[1][0]}: free[l, y][x] -= 1  # the next net sees this one
        for a, b in edges:
            k, m = sorted((a[0], b[0])); x0, x1 = sorted((a[1], b[1])); y0, y1 = sorted((a[2], b[2]))
            print(name, L[k], L[m], x0 * C, y0 * C, x1 * C + C, y1 * C + C, file=out)
        n = sum(a[0] == b[0] for a, b in edges); mended += 1; added += n; longest = max(longest, n)
print(f"[INFO] {len(nets)} nets looked at, {mended} mended, {added * C / 1000:.0f} um of route added, longest piece {longest * C / 1000:.0f} um, {len(failed)} without a way: {failed[:8]}")
sys.exit(bool(failed))
