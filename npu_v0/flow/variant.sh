#!/bin/bash
# usage: variant.sh <config> <tag> '<python dict of overrides>'    (inside the iic container)
# e.g.   variant.sh npu npu_area2 "{'SYNTH_STRATEGY': 'AREA 2'}"
# Same flow as run.sh with some variables changed; comparison only.
cd "$(dirname "$0")"; c=$2.tmp.json; rm -rf runs/$2
python3 -c "import json,sys;c=json.load(open('$1.json'));c.update($3);json.dump(c,open('$c','w'))"
CFG=$c ./run.sh $2 --to OpenROAD.STAPrePNR; r=$?; rm -f $c; echo "$2 exit $r"
