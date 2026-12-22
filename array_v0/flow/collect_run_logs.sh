#!/bin/bash
# usage: collect_run_logs.sh <tag>   (from array_v0/flow, after runs/<tag> finished)
# writes logs/<tag>.tail.txt     last 60 lines of logs/<tag>.log (LibreLane warning summary + result)
#        logs/<tag>.antenna.txt  antenna counts of every step that checks or repairs antennas:
#          check_antennas (ANT-0002 nets / ANT-0001 pins) and repair_antennas (GRT-0012, counted
#          against the limit tightened by GRT/DRT ratio margin, so it is larger), plus diode counts
t=$1; r=runs/$t
tail -n 60 logs/$t.log > logs/$t.tail.txt
{
  echo "# antenna counts for run $t (made by collect_run_logs.sh)"
  for d in $(ls -d $r/[0-9]*-openroad-checkantennas* $r/[0-9]*-openroad-repairantennas* $r/[0-9]*-openroad-detailedrouting* 2>/dev/null | sort -V); do
    echo "== $(basename $d)"
    grep -hE "ANT-000[12]|GRT-0012|antenna repair iteration|GRT-0243|Inserted [0-9]+ diodes|diode" $d/*.log 2>/dev/null \
      | grep -vE "^\+ |sky130_fd_sc_hd__diode_2 -ratio" | sed 's/^\s*//'
    so=$d/state_out.json
    [ -f $so ] && python3 -c "import json,sys;m=json.load(open('$so'))['metrics'];print('metrics:',{k:v for k,v in m.items() if 'antenna' in k})"
  done
} > logs/$t.antenna.txt
echo "wrote logs/$t.tail.txt logs/$t.antenna.txt"
