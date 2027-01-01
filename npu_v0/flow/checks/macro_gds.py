#!/usr/bin/env python3
"""Two checks of the SRAM macros in the final layout (sign-off definition v0.3).
usage (container): macro_gds.py LAYOUT.gds OUT.json [--top npu_top]
1. same: every SRAM macro in the layout, flattened layer by layer (shapes and texts), equals the PDK's GDS of the macro.
2. touch: everything drawn outside the macros (wires, vias, supply grid, fill) against the macro's own shapes on the same
   metal and via layers. Overlap is allowed only on the pin shapes of the LEF. A wire that only touches macro metal without
   touching a pin counts too: to DRC and LVS that looks like one piece of metal."""
import collections, hashlib, json, multiprocessing, os, sys, time
t0 = time.time()
import klayout.db as kdb
gds, out = sys.argv[1:3]; top = sys.argv[sys.argv.index("--top") + 1] if "--top" in sys.argv else "npu_top"
M = "RM_IHPSG13_1P_1024x64_c2_bm_bist"; P = "/foss/pdks/ihp-sg13g2/libs.ref/sg13g2_sram"
LAY = {"Metal1": (8, 0), "Via1": (19, 0), "Metal2": (10, 0), "Via2": (29, 0), "Metal3": (30, 0), "Via3": (49, 0), "Metal4": (50, 0), "Via4": (66, 0),
       "Metal5": (67, 0), "TopVia1": (125, 0), "TopMetal1": (126, 0), "TopVia2": (133, 0), "TopMetal2": (134, 0)}
FILLT = 22     # datatype of the fill shapes on the metal layers
L = kdb.Layout(); L.read(gds); T = L.cell(top); R = kdb.Layout(); R.read(f"{P}/gds/{M}.gds"); C = R.cell(M); assert L.dbu == R.dbu
texts = lambda lay, c, k: collections.Counter() if k is None else collections.Counter(str(it.shape().text.transformed(it.trans())) for it in iter_texts(c, k))
def iter_texts(c, k):
    it = c.begin_shapes_rec(k); it.shape_flags = kdb.Shapes.STexts
    while not it.at_end(): yield it; it.next()
inst = []
for i in T.each_inst():
    if i.cell.name.startswith("RM_"):
        assert not i.is_regular_array(); inst.append(i)
deep = sum(c.name.startswith(M) for c in L.each_cell() if c.cell_index() not in {i.cell.cell_index() for i in inst} and not any(c.cell_index() in i.cell.called_cells() for i in inst))
# 1. same as the PDK
same = {}; diff = 0
def one(job):
    ci, y = job; c = L.cell(ci); a, b = L.find_layer(*y), R.find_layer(*y)
    ra = kdb.Region() if a is None else kdb.Region(c.begin_shapes_rec(a)).merged(); rb = kdb.Region() if b is None else kdb.Region(C.begin_shapes_rec(b)).merged()
    ta, tb = texts(L, c, a), texts(R, C, b); return c.name, y, (ra ^ rb).count() + sum(((ta - tb) + (tb - ta)).values())
jobs = [(ci, y) for ci in sorted({i.cell.cell_index() for i in inst}) for y in sorted({(x.layer, x.datatype) for l in (L, R) for x in l.layer_infos()})]
with multiprocessing.get_context("fork").Pool(int(os.environ.get("JOBS", 4))) as pool:
    for name, y, n in pool.imap_unordered(one, jobs, 1):
        if n: same[f"{name} {y[0]}/{y[1]}"] = n; diff += n
print("same as the PDK:", diff, same, f"{time.time() - t0:.0f} s", flush=True)
# 2. pins of the LEF, in macro coordinates
pins = collections.defaultdict(kdb.Region); lay = None; n_pin = 0; inpin = False
for l in open(f"{P}/lef/{M}.lef"):
    w = l.split()
    if w[:1] == ["PIN"]: inpin = True; n_pin += 1
    elif w[:1] == ["OBS"]: inpin = False
    elif w[:1] == ["LAYER"]: lay = w[1]
    elif w[:1] == ["RECT"] and inpin: pins[lay].insert(kdb.DBox(*map(float, w[1:5])).to_itype(L.dbu))
O = L.dup(); OT = O.cell(top)       # the layout without the macros
for i in [x for x in OT.each_inst() if x.cell.name.startswith("RM_")]: i.delete()
touch = {}; bad = 0; drawn = {}
for n, y in LAY.items():
    k = L.find_layer(*y); pin = pins[n].merged(); own = {}; drawn[n] = 0
    for i in inst:                   # in the coordinates of the macro
        c = i.cell.cell_index()
        if c not in own: own[c] = kdb.Region() if k is None else kdb.Region(i.cell.begin_shapes_rec(k)).merged()
        mine = own[c]; box = i.cell.bbox(); ext = kdb.Region()
        for d in (y[1], FILLT):
            q = O.find_layer(y[0], d)
            if q is not None: ext += kdb.Region(kdb.RecursiveShapeIterator(O, OT, q, box.transformed(i.trans), False))
        ext = ext.transformed(i.trans.inverted()).merged(); drawn[n] += ext.count()
        if mine.is_empty() or ext.is_empty(): continue
        ov = (ext & mine) - pin; lone = ext.interacting(mine).not_interacting(pin)
        if ov.count() or lone.count():
            q = touch.setdefault(n, {"overlap_um2": 0, "overlap_shapes": 0, "touching_without_pin": 0, "where": []})
            q["overlap_um2"] += ov.area() * L.dbu ** 2; q["overlap_shapes"] += ov.count(); q["touching_without_pin"] += lone.count()
            q["where"] += [f"{i.trans} {p.bbox().to_dtype(L.dbu)}" for p in list((ov + lone).each())[:3]]; bad += ov.count() + lone.count()
    print(n, "outside shapes over macros", drawn[n], touch.get(n, "ok"), f"{time.time() - t0:.0f} s", flush=True)
r = {"complete": len(inst) > 0 and n_pin > 100, "sha256": hashlib.sha256(open(gds, "rb").read()).hexdigest(), "macros": len(inst) + deep, "macros_directly_in_top": len(inst),
     "orientations": sorted(str(i.trans) for i in inst), "layers_compared": len(jobs), "differences_from_pdk": diff, "different_layers": same, "touch_count": bad, "touch": touch, "outside_shapes_over_macros": drawn, "lef_pins": n_pin}
json.dump(r, open(out, "w"), indent=1); print({k: v for k, v in r.items() if k not in ("sha256",)})
sys.exit(1 if diff or bad or len(inst) != 6 else 0)
