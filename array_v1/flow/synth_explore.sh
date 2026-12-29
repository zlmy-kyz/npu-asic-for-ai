#!/bin/bash
# usage: synth_explore.sh [strategy ...]     (inside the iic container)     step 1 of spec v1.2
# N = 8 synthesis with every LibreLane strategy, without the generic abc pass
# (plugin EZ130.Synthesis), up to the pre-layout STA, then scripts/prelayout_sta.py.
# ref_area3 = AREA 3 with the generic abc pass, for the before / after comparison.
# Runs: runs/syn8_<name>, logs/syn8_<name>.{log,exit}; at most J at a time.
cd "$(dirname "$0")"; J=${J:-3}
one() { n=$1; s=$2; g=$3; c=syn8_$n.tmp.json; t=syn8_$n; rm -rf runs/$t
  python3 -c "import json;c=json.load(open('n8.json'));c.update(SYNTH_STRATEGY='$s',SYNTH_GENERIC_ABC=$g);json.dump(c,open('$c','w'))"
  CFG=$c ./run.sh $t --to OpenROAD.STAPrePNR; rm -f $c
  python3 ../scripts/prelayout_sta.py runs/$t/*[0-9]-*-synthesis runs/$t/*-openroad-staprepnr runs/$t/prelayout > runs/$t/prelayout.txt 2>&1; r=$?; echo "$t flow $(cat logs/$t.exit) sta $r $(cat logs/$t.time)s"; }
L=(${@:-ref_area3 area_3 default area_0 area_1 area_2 delay_0 delay_1 delay_2 delay_3 delay_4})
for n in "${L[@]}"; do while [ $(jobs -r | wc -l) -ge $J ]; do wait -n; done
  case $n in ref_*) s=${n#ref_}; g=True;; *) s=$n; g=False;; esac
  s=$(sed -E 's/area_?/AREA /; s/delay_?/DELAY /; s/default/DEFAULT/' <<< $s); one $n "$s" $g & done; wait
