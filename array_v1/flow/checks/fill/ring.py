"""klayout -b -r ring.py -rd mode=add|remove -rd i=in.gds -rd o=out.gds
The PDK fill macros fill only inside an EdgeSeal ring (39/0). A block has none,
so a ring just outside the die is added for the macros and taken out again."""
import pya
l = pya.Layout(); l.read(i); c = l.top_cell(); k = l.layer(39, 0)
if mode == "add":
    assert pya.Region(c.begin_shapes_rec(k)).is_empty()
    # the hole is 1 um inside the die, so that no fill touches the block edge
    b = pya.Box(*[int(round(float(v) / l.dbu)) for v in die.split(",")]).enlarged(-int(1 / l.dbu))
    c.shapes(k).insert(pya.Region(b.enlarged(int(5 / l.dbu))) - pya.Region(b))
else: c.shapes(k).clear(); assert pya.Region(c.begin_shapes_rec(k)).is_empty()
l.write(o)
