"""Fill shapes (datatype 22) of the filled GDS as "layer x1 y1 x2 y2" in dbu (1 nm), for rcx.tcl."""
import collections, sys
import klayout.db as db
W = sys.argv[1]; ly = db.Layout(); ly.read(W + "/in/pe_array.filled.gds"); top = ly.top_cell(); n = collections.Counter()
assert ly.dbu == 0.001
with open(W + "/ext/fill.txt", "w") as f:
    for num, name in ((8, "Metal1"), (10, "Metal2"), (30, "Metal3"), (50, "Metal4"), (67, "Metal5"), (126, "TopMetal1"), (134, "TopMetal2")):
        for p in db.Region(top.begin_shapes_rec(ly.find_layer(num, 22))).each():
            assert p.is_box(); b = p.bbox(); f.write(f"{name} {b.left} {b.bottom} {b.right} {b.top}\n"); n[name] += 1
print("fill shapes", sum(n.values()), dict(n))
