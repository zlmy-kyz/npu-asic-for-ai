#!/bin/bash
# usage: fill.sh IN.gds OUT.gds [LOG]        density fill of the finished block
# 1. TopMetal1/2: the PDK's filler.py, unchanged (inside a helper ring, see fill/ring.py)
# 2. Metal1-5: fill/fill2.py    3. Activ: fill/fill_act.py    (GatPoly needs none: 28 % drawn, 15 % required)
# 2 and 3 are the user's SoC scripts: the PDK pattern for these layers (1 um
# squares every 2.5-3 um) cannot reach the 35 % minimum density.
export PDK_ROOT=/foss/pdks PDK=ihp-sg13g2 KLAYOUT_PATH=/foss/pdks/ihp-sg13g2/libs.tech/klayout
H=$(cd "$(dirname "$0")"; pwd); i=$(realpath "$1"); o=$(realpath -m "$2"); L=$(realpath -m "${3:-$o.log}"); W=$(mktemp -d); T=npu_top; rm -f "$o"; : > $L
die=$(python3 -c "
import klayout.db as k; l=k.Layout(); l.read('$i'); c=l.cell('$T'); q=l.find_layer(189,4); b=(c.bbox_per_layer(q) if q is not None else c.bbox()); print(b.left*l.dbu,b.bottom*l.dbu,b.right*l.dbu,b.top*l.dbu,sep=',')")
run() { echo "## $*" >> $L; "$@" >> $L 2>&1 || { echo "fill: step failed: $*"; tail -3 $L; exit 2; }; }
run klayout -b -r $H/fill/ring.py -rd mode=add -rd i=$i -rd o=$W/a.gds -rd die=$die
run klayout -n sg13g2 -zz -r $PDK_ROOT/$PDK/libs.tech/klayout/tech/scripts/filler.py -rd output_file=$W/b.gds -rd no_activ=1 -rd no_metal=1 $W/a.gds
run klayout -b -r $H/fill/ring.py -rd mode=remove -rd i=$W/b.gds -rd o=$W/c.gds
python3 -c "import json; json.dump([int(round(float(v)*1000)) for v in '$die'.split(',')], open('$W/bbox.json','w'))"
# one process per metal and four for Activ, JOBS at a time; the layers do not depend on each other
N=4; { for m in 8 10 30 50 67; do echo "klayout -b -r $H/fill/fill2.py -rd i=$W/c.gds -rd top=$T -rd layer=$m -rd bbox=$W/bbox.json -rd o=$W/m$m.gds > $W/m$m.log 2>&1"; done
for ((k=0;k<N;k++)); do echo "klayout -b -r $H/fill/fill_act.py -rd mode=calc -rd i=$W/c.gds -rd top=$T -rd dir=$W -rd part=$k -rd parts=$N > $W/p$k.log 2>&1"; done; } | xargs -P ${JOBS:-4} -I{} bash -c '{}'; cat $W/m*.log $W/p*.log >> $L
for m in 8 10 30 50 67; do [ -s $W/m$m.gds ] || { echo "fill: metal layer $m missing"; exit 2; }; done
run python3 $H/fill/join_metal.py $W/c.gds $T $W/d.gds $W/m8.gds $W/m10.gds $W/m30.gds $W/m50.gds $W/m67.gds
run klayout -b -r $H/fill/fill_act.py -rd mode=join -rd i=$W/d.gds -rd o=$o -rd top=$T -rd dir=$W -rd parts=$N
rm -rf $W; [ -s "$o" ] || { echo "fill: no output"; exit 2; }; grep -E "density" $L; echo "fill: done"
