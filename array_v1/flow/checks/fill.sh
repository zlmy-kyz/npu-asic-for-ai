#!/bin/bash
# usage: fill.sh IN.gds OUT.gds [LOG]        density fill of the finished block
# 1. TopMetal1/2: the PDK's filler.py, unchanged (inside a helper ring, see fill/ring.py)
# 2. Metal1-5: fill/fill2.py    3. Activ: fill/fill_act.py    (GatPoly needs none: 28 % drawn, 15 % required)
# 2 and 3 are the user's SoC scripts: the PDK pattern for these layers (1 um
# squares every 2.5-3 um) cannot reach the 35 % minimum density.
export PDK_ROOT=/foss/pdks PDK=ihp-sg13g2 KLAYOUT_PATH=/foss/pdks/ihp-sg13g2/libs.tech/klayout
H=$(cd "$(dirname "$0")"; pwd); i=$(realpath "$1"); o=$(realpath -m "$2"); L=$(realpath -m "${3:-$o.log}"); W=$(mktemp -d); T=pe_array; rm -f "$o"; : > $L
die=$(python3 -c "
import klayout.db as k; l=k.Layout(); l.read('$i'); c=l.cell('$T'); q=l.find_layer(189,4); b=(c.bbox_per_layer(q) if q is not None else c.bbox()); print(b.left*l.dbu,b.bottom*l.dbu,b.right*l.dbu,b.top*l.dbu,sep=',')")
run() { echo "## $*" >> $L; "$@" >> $L 2>&1 || { echo "fill: step failed: $*"; tail -3 $L; exit 2; }; }
run klayout -b -r $H/fill/ring.py -rd mode=add -rd i=$i -rd o=$W/a.gds -rd die=$die
run klayout -n sg13g2 -zz -r $PDK_ROOT/$PDK/libs.tech/klayout/tech/scripts/filler.py -rd output_file=$W/b.gds -rd no_activ=1 -rd no_metal=1 $W/a.gds
run klayout -b -r $H/fill/ring.py -rd mode=remove -rd i=$W/b.gds -rd o=$W/c.gds
run klayout -b -r $H/fill/fill2.py -rd i=$W/c.gds -rd o=$W/d.gds -rd top=$T
python3 -c "import json; json.dump([int(round(float(v)*1000)) for v in '$die'.split(',')], open('$W/bbox.json','w'))"
run klayout -b -r $H/fill/fill_act.py -rd mode=calc -rd i=$W/d.gds -rd top=$T -rd dir=$W -rd part=0 -rd parts=1
run klayout -b -r $H/fill/fill_act.py -rd mode=join -rd i=$W/d.gds -rd o=$o -rd top=$T -rd dir=$W -rd parts=1
rm -rf $W; [ -s "$o" ] || { echo "fill: no output"; exit 2; }; grep -E "density" $L; echo "fill: done"
