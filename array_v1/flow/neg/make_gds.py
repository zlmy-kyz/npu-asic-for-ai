#!/usr/bin/env python3
"""Break a finished layout in one known way (counter-examples of step 0).

usage: make_gds.py CASE IN.gds ROUTED.def OUT.gds      prints one line: what was changed, where
cases
  short       a Metal2 bar joins two neighbouring signal wires of different nets
  open        one Via2 of a signal net is removed
  rail_open   every Via1 on one VPWR standard-cell rail is removed (rail floats)
  spacing     a Metal2 square 0.10 um away from a signal wire (rule M2.b: 0.21)
  recommended TopMetal2 plates 6 and 2.5 um wide, 3 um apart, 60 um long: the
              mandatory TM2.b (2.00) holds, only the recommended TM2.bR (5.00) does not
  wide_both   two Metal2 plates 1 um wide, 0.21 um apart, 20 um long: M2.b (0.21) holds,
              M2.e (0.24 next to a wide line) does not; the PDK deck misses it when both are wide
  maximal     a Metal2 fill square 0.70 um wide (M2Fil.a1, only in the maximal deck)
  density     all Metal3 fill shapes are removed
  antenna     a 60 x 60 um Metal3 plate on an input pin that drives gates and has no diode
  xor         one 0.20 x 0.20 um Metal4 square is added
"""
import re, sys
import klayout.db as kdb
case, src, deff, dst = sys.argv[1:5]
L = kdb.Layout(); L.read(src); top = L.cell("pe_array"); dbu = L.dbu
lay = {"Metal1": (8, 0), "Metal2": (10, 0), "Metal3": (30, 0), "Metal4": (50, 0), "Metal5": (67, 0), "TopMetal1": (126, 0), "TopMetal2": (134, 0)}
ix = lambda n, d=0: L.layer(lay[n][0], d)
u = lambda v: int(round(v / dbu))
D = open(deff).read(); U = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", D)[1]) if re.search(r"UNITS DISTANCE MICRONS (\d+)", D) else 1000
nets = {}      # net -> [(layer, x1, y1, x2, y2)] straight segments, um
pins = {}      # net -> connection list
sec = D[D.index("\nNETS "):D.index("END NETS")]
for b in re.split(r"\n\s*- ", sec)[1:]:
    n = b.split()[0]; w = b.split("+ ROUTED", 1); pins[n] = re.findall(r"\(\s*(\S+)\s+(\S+)\s*\)", w[0]); s = []
    if len(w) == 2:
        for l in re.split(r"\n\s*NEW ", w[1]):
            m = re.match(r"\s*(\w+)\s+(?:TAPER\w*\s+)?\(\s*(\d+)\s+(\d+)[^)]*\)\s*\(\s*(\*|\d+)\s+(\*|\d+)", l)
            if m:
                x, y = int(m[2]), int(m[3]); s.append((m[1], x / U, y / U, (x if m[4] == "*" else int(m[4])) / U, (y if m[5] == "*" else int(m[5])) / U))
    nets[n] = s
v2 = sorted((x1, min(y1, y2), max(y1, y2), n) for n, s in nets.items() for l, x1, y1, x2, y2 in s if l == "Metal2" and x1 == x2 and abs(y1 - y2) > 3)
def box(layer, x1, y1, x2, y2): top.shapes(ix(layer)).insert(kdb.Box(u(x1), u(y1), u(x2), u(y2)))
def near():
    """two different signal nets on Metal2, nothing between them"""
    for i, a in enumerate(v2):
        for b in v2[i + 1:]:
            if b[0] - a[0] > 0.9: break
            y0, y1 = max(a[1], b[1]), min(a[2], b[2])
            if b[0] - a[0] > 0.3 and b[3] != a[3] and y1 - y0 > 2: return a, b, (y0 + y1) / 2
    sys.exit("no pair of neighbouring wires")
if case == "short":
    a, b, y = near(); box("Metal2", a[0], y - 0.1, b[0], y + 0.1); print(f"Metal2 bar x {a[0]:.3f}-{b[0]:.3f} y {y:.3f} joins nets {a[3]} and {b[3]}")
elif case in ("open", "rail_open"):
    V = [i for i in top.each_inst() if re.match(r"(?i)via", i.cell.name) or "VIA" in i.cell.name.upper()]
    cut = {"open": (29, 0), "rail_open": (19, 0)}[case]; k = L.find_layer(*cut)
    if case == "open":
        ends = {}
        for n, s in nets.items():
            if n == "clk": continue
            m2 = {(x, y) for l, x1, y1, x2, y2 in s if l == "Metal2" for x, y in ((x1, y1), (x2, y2))}; m3 = {(x, y) for l, x1, y1, x2, y2 in s if l == "Metal3" for x, y in ((x1, y1), (x2, y2))}
            if len(m2 & m3) == 1 and len(pins[n]) == 2: ends[tuple(u(c) for c in list(m2 & m3)[0])] = n
        for i in V:
            c = i.bbox_per_layer(k).center(); n = ends.get((c.x, c.y))
            if n and not i.bbox_per_layer(k).empty():
                print(f"Via2 of net {n} at ({c.x*dbu:.3f}, {c.y*dbu:.3f}) removed"); i.delete(); break
        else: sys.exit("no single Via2 found")
    else:
        rows = [(int(m[2]) / U, m[1]) for m in re.finditer(r"NEW Metal1 \d+ \+ SHAPE FOLLOWPIN \( \d+ (\d+) \)", D)] if 0 else None
        sp = D[D.index("SPECIALNETS"):D.index("END SPECIALNETS")]; vp = re.search(r"- VPWR.*?;", sp, re.S)[0]
        ys = sorted({int(m) for m in re.findall(r"Metal1 \d+ \+ SHAPE FOLLOWPIN \( \d+ (\d+) \)", vp)}); y = ys[len(ys) // 2] / U
        kill = [i for i in V if not i.bbox_per_layer(k).empty() and abs(i.bbox_per_layer(k).center().y * dbu - y) < 0.35 and i.bbox_per_layer(k).width() * dbu > 0.5]
        for i in kill: i.delete()
        print(f"{len(kill)} Via1 arrays on the VPWR rail at y = {y:.3f} removed")
        if not kill: sys.exit("no rail vias found")
elif case == "spacing":
    a, b, y = near(); x = a[0] - 0.1 - 0.10 - 0.20   # half width 0.10, gap 0.10, bar 0.20
    box("Metal2", x, y - 0.5, x + 0.20, y + 0.5); print(f"Metal2 bar 0.10 um from net {a[3]} at ({x:.3f}, {y:.3f})")
elif case == "recommended":
    b = top.dbbox(); x, y = b.right + 30, b.bottom
    box("TopMetal2", x, y, x + 6, y + 60); box("TopMetal2", x + 9, y, x + 11.5, y + 60)
    print(f"TopMetal2 plates 6 and 2.5 um wide, 60 um long, 3 um apart, at ({x:.3f}, {y:.3f}), outside the array")
elif case == "wide_both":
    b = top.dbbox(); x, y = b.right + 10, b.bottom
    box("Metal2", x, y, x + 1, y + 20); box("Metal2", x + 1.21, y, x + 2.21, y + 20)
    print(f"two Metal2 plates 1 x 20 um, 0.21 um apart, at ({x:.3f}, {y:.3f}), outside the array")
elif case == "maximal":
    b = top.dbbox(); x = b.right + 20; top.shapes(L.layer(10, 22)).insert(kdb.Box(u(x), 0, u(x + 0.7), u(5))); print(f"Metal2 fill 0.70 x 5 um at ({x:.3f}, 0)")
elif case == "density":
    n = 0; k = L.find_layer(30, 22)
    for c in L.each_cell(): n += c.shapes(k).size(); c.shapes(k).clear()
    print(f"all Metal3 fill removed ({n} shapes in the cells)")
elif case == "antenna":
    sec = D[D.index("\nPINS "):D.index("END PINS")]; ant = {i for i in re.findall(r"- (\S+) ANTENNA2? ", D)}
    b = top.dbbox()
    for m in re.finditer(r"- (\S+) \+ NET (\S+) \+ DIRECTION INPUT.*?LAYER Metal3 \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \).*?PLACED \( (\d+) (\d+) \) (\w+)", sec, re.S):
        if any(i in ant for i, _ in pins[m[2]]) or int(m[7]) / U > 5: continue
        y = int(m[8]) / U; box("Metal3", -70, y - 0.1, 0.4, y + 0.1); box("Metal3", -70, y - 30, -10, y + 30)
        print(f"60 x 60 um Metal3 plate outside the die on input {m[1]}, joined at (0.2, {y:.3f}); net has no diode"); break
    else: sys.exit("no input pin on the left edge")
elif case == "xor":
    box("Metal4", 100, 100, 100.2, 100.2); print("Metal4 square 0.20 x 0.20 um at (100, 100)")
else: sys.exit("unknown case")
L.write(dst)
