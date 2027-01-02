#!/usr/bin/env bash
# build.sh DIR [FROM] : synthesis, layout, checks and both bitstreams of soc_v1, in Git Bash. DIR: folder made by
# setup.sh. About 75 minutes, 6 GB of memory. FROM: start at this step (synth close hold repair final cmp sim bit
# slide). Stops at the first check that fails; exit code 0: everything passed. VIVADO = vivado.bat of 2019.2.
#   synth   ck_cross (check.tcl): the paths between the two clocks
#   close   placement and routing at 160 MHz until at most 0.15 ns are missing; hold: clock levels once more
#   repair  one LUT that phys_opt_design gets wrong (ISSUES_soc_v1.md, 23). If netcmp.py names another one, this
#           is the place where it belongs
#   final   155 MHz, all of M7
#   cmp     netcmp.py: the logic in front of every register is the one before the placement
#   sim     the final netlist loads three bytes through the serial port, like the boot program on the board
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd); cd "${1:?usage: build.sh DIR [FROM]}" || exit 1; from=${2:-synth}
V=${VIVADO:-/d/Xilinx/Vivado/2019.2/bin/vivado.bat}; B=$(dirname "$V"); D=build/vivado/w3_div50; w=$(cygpath -m "$here")
step() { [ "$from" = "$1" ] && from=; [ -z "$from" ]; }        # is it the turn of this step?
run() {  # MODE ARGUMENTS... : impl.tcl
  "$V" -mode batch -nojournal -log "$1.log" -source "$w/impl.tcl" -tclargs "$@" > /dev/null 2>&1
  grep -q "^IMPL $1 DONE" "$1.log" || { echo "BAD  $1, $(date +%T)"; grep -E "^ERROR|while executing" "$1.log" | head -3; exit 1; }
}
if step synth; then run synth; grep "^M7 BAD" synth.log && exit 1; echo "ok   synth, $(date +%T)"; fi
if step close; then run close Explore 0.125; cp $D/route.dcp $D/route_first.dcp; echo "ok   close, $(date +%T): $(tail -1 $D/close.log)"; fi
if step hold; then rm -f $D/route_hold.dcp; run hold 1; [ -s $D/route_hold.dcp ] && cp $D/route_hold.dcp $D/route.dcp; echo "ok   hold, $(date +%T): $(grep '^IMPL hold best' hold.log)"; fi
if step repair; then run repair; echo "ok   repair, $(date +%T): $(grep '^IMPL round 2, clock' repair.log)"; fi
if step final; then run final 155; grep -E "^M7 BAD" final.log; grep -q "^IMPL PASS" final.log || exit 1; echo "ok   final, $(date +%T): $(grep -c '^M7 ok' final.log) checks; $(grep '^IMPL final 155' final.log)"; fi
if step cmp; then
  for x in opt final; do "$V" -mode batch -nojournal -log dump_$x.log -source "$w/netdump.tcl" -tclargs $D/$x.dcp $D/net_$x.txt > /dev/null 2>&1 & done; wait
  python "$here/netcmp.py" $D/net_opt.txt $D/net_final.txt > $D/netcmp.txt; r=$?; tail -12 $D/netcmp.txt; rm -f $D/net_opt.txt $D/net_final.txt
  [ $r = 0 ] || { echo "BAD  cmp"; exit 1; }; echo "ok   cmp, $(date +%T)"
fi
if step sim; then
  s=$D/netsim_ld; rm -rf $s; mkdir -p $s; "$V" -mode batch -nojournal -log net.log -source "$w/netsim/net.tcl" -tclargs $D/final.dcp $s/net.v > /dev/null 2>&1
  ( cd $s; "$B/xvlog.bat" -nolog "$(cygpath -m "$B/..")/data/verilog/src/glbl.v" net.v; "$B/xvlog.bat" -nolog -sv "$w/netsim/tb_ld.sv"
    "$B/xelab.bat" -nolog -L unisims_ver -L unimacro_ver -L secureip -timescale 1ps/1ps -O3 -mt 8 tb_ld glbl -s net; "$B/xsim.bat" net -nolog -R ) > $s/log.txt 2>&1
  got=$(grep -E 'got' $s/log.txt | sed 's/.*got //' | tr -d '\r' | tr '\n' ' '); echo "     $got"
  case "$got" in "0d 0a 42 4f 4f 54 20 03 01 50 41 4b 4b 4b 12 34 56 "*) echo "ok   sim, $(date +%T)";; *) echo "BAD  sim"; exit 1;; esac
fi
if step bit; then run bit; echo "ok   bit, $(date +%T): $(sha256sum < $D/top.bit | cut -c1-64)"; fi
if step slide; then run slide; grep -E "^M7 BAD" slide.log; grep -q "^IMPL PASS" slide.log || exit 1; echo "ok   slide, $(date +%T): $(sha256sum < $D/slide/slide.bit | cut -c1-64)"; fi
echo "ALL PASS"
