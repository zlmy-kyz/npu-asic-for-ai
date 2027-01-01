"""Routes for a few nets, see route_procs.tcl: usage mend_routes.py GRID NETS OUT [SHORTER]
With SHORTER (um): the other way round, looks for a new route from nothing and takes it only if it is at least that much shorter.
Shortest path from each pin that is not on the net's route to that route, over routing cells with a free track on that layer.
A via costs as much as 4 cells. OUT gets the added guides only. Stops with an error if a pin cannot be reached without overflow."""
import heapq, sys
L = ["Metal1", "Metal2", "Metal3", "Metal4", "Metal5", "TopMetal1"]; VERT = {1, 3, 5}; free = {}; C = 6300
for l in open(sys.argv[1]):
    a = l.split()
    if a[0] in "XY": globals()[a[0]] = list(map(int, a[1:]))
    else: free[L.index(a[0]), int(a[1])] = list(map(int, a[2:]))
room = lambda l, x, y: free[l, y][x] if l and 0 <= x < len(X) and 0 <= y < len(Y) else 0
cell = lambda A, v: min(v // C, len(A) - 1)
assert all(v == i * C for i, v in enumerate(X)) and all(v == i * C for i, v in enumerate(Y))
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
        if room(l, x, y) > 0: N += [(l, a, b, 1) for a, b in (((x, y - 1), (x, y + 1)) if l in VERT else ((x - 1, y), (x + 1, y))) if room(l, a, b) > 0]
        for k, a, b, w in N:
            if d + w < D.get((k, a, b), 1 << 30): D[k, a, b] = d + w; P[k, a, b] = c; heapq.heappush(q, (d + w + far(a, b), d + w, (k, a, b)))
nets = []; length = {}; clock = set(); SHORTER = int(float(sys.argv[4]) * 1000 / C) if len(sys.argv) > 4 else 0
for l in open(sys.argv[2]):
    p = l.split()
    if p[0] in "NK": nets.append((p[1], [(L.index(a), cell(X, int(b)), cell(Y, int(c))) for a, b, c in zip(p[2::3], p[3::3], p[4::3])], set())); length[p[1]] = 0; p[0] == "K" and clock.add(p[1])
    else:
        k, m = L.index(p[1]), L.index(p[2]); x0, y0, x1, y1 = (int(v) // C for v in p[3:]); length[nets[-1][0]] += max(x1 - x0, y1 - y0) - 1
        if not SHORTER: nets[-1][2].update((z, x, y) for z in {k, m} for x in range(x0, x1) for y in range(y0, y1))
nets.sort(key=lambda n: n[0] not in clock)  # the clock first
mended = added = longest = 0; failed = []
with open(sys.argv[3], "w") as out:
    for name, pins, tree in nets:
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
            if failed and failed[-1] == name: failed.pop(); continue
            if n > length[name] - SHORTER: continue
            print(f"[INFO] {name}: {length[name] * C / 1000:.0f} -> {n * C / 1000:.0f} um")
        for c in {c for e in edges if e[0][0] == e[1][0] for c in e}: free[c[0], c[2]][c[1]] -= 2 if name in clock else 1  # the next net sees this one
        for a, b in edges:
            k, m = sorted((a[0], b[0])); x0, x1 = sorted((a[1], b[1])); y0, y1 = sorted((a[2], b[2]))
            print(name, L[k], L[m], X[x0], Y[y0], X[x1] + C, Y[y1] + C, file=out)
        n = sum(a[0] == b[0] for a, b in edges); mended += 1; added += n; longest = max(longest, n)
print(f"[INFO] {len(nets)} nets looked at, {mended} mended, {added * C / 1000:.0f} um of route added, longest piece {longest * C / 1000:.0f} um, {len(failed)} without a way: {failed[:8]}")
sys.exit(bool(failed))
