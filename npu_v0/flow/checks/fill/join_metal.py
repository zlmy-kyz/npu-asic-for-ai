"""join_metal.py IN.gds TOP OUT.gds FILL1.gds ...   put the fill cells made by fill2.py (layer=...) into the layout"""
import sys
import klayout.db as kdb
i, top, o, *fs = sys.argv[1:]; l = kdb.Layout(); l.read(i); c = l.cell(top)
for f in fs:
    t = kdb.Layout(); t.read(f); s = t.top_cell(); assert t.dbu == l.dbu and l.cell(s.name) is None, f
    n = l.create_cell(s.name); n.copy_tree(s); c.insert(kdb.CellInstArray(n.cell_index(), kdb.Trans()))
    k = sum(x.shapes(y).size() for x in t.each_cell() for y in t.layer_indexes()); print(s.name, k, "shapes", sum(n.shapes(y).size() for y in l.layer_indexes()))
    assert k == sum(n.shapes(y).size() for y in l.layer_indexes()) > 0
l.write(o)
