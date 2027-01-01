#!/usr/bin/env python3
"""Prove that filling changed nothing but the fill layers.

usage: fill_diff.py BEFORE.gds AFTER.gds OUT.json [--top npu_top]
Every layer/datatype of both layouts is flattened, merged and XORed. Fill
layers (datatype 22 of Activ 1, GatPoly 5, Metal1-5 8/10/30/50/67, TopMetal1/2
126/134) may only gain shapes; every other layer must have an empty XOR.
Texts are compared as a list. differences = XOR shapes + text differences on
all non-fill layers + fill shapes that were there before and are gone.
"""
import collections, hashlib, json, sys
import klayout.db as kdb
a, b, out = sys.argv[1:4]; top = "npu_top"
FILL = {(n, 22) for n in (1, 5, 8, 10, 30, 50, 67, 126, 134)}
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
L = []
for p in (a, b):
    l = kdb.Layout(); l.read(p); L.append((l, l.cell(top)))
assert L[0][0].dbu == L[1][0].dbu
lay = sorted({(i.layer, i.datatype) for l, _ in L for i in l.layer_infos()})
r = {"before_sha256": sha(a), "filled_sha256": sha(b), "dbu": L[0][0].dbu, "layers": {}, "fill_shapes": {}, "differences": 0}
for y in lay:
    R = []; T = []
    for l, c in L:
        k = l.find_layer(*y)
        R.append(kdb.Region() if k is None else kdb.Region(c.begin_shapes_rec(k)).merged())
        t = collections.Counter()
        if k is not None:
            it = c.begin_shapes_rec(k); it.shape_flags = kdb.Shapes.STexts
            while not it.at_end(): t[str(it.shape().text.transformed(it.trans()))] += 1; it.next()
        T.append(t)
    if y in FILL:
        r["fill_shapes"]["%d/%d" % y] = R[1].count(); d = (R[0] - R[1]).count()
    else: d = (R[0] ^ R[1]).count() + sum(((T[0] - T[1]) + (T[1] - T[0])).values())
    r["layers"]["%d/%d" % y] = d; r["differences"] += d
r["complete"] = True
json.dump(r, open(out, "w"), indent=1)
print("fill_diff differences", r["differences"], "fill shapes", r["fill_shapes"])
sys.exit(1 if r["differences"] else 0)
