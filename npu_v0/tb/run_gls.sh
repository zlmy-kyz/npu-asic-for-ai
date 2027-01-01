#!/usr/bin/env bash
# Gate-level simulation of npu_top with a netlist of the EZ130 cells: no delays, flip-flops
# and SRAMs start with random values. The testbench is tb_npu.sv with +define+GLS: it only
# uses the ports, and the right results come from the TFLite reference, not from the RTL.
#
#   usage: tb/run_gls.sh NETLIST OUTDIR          NETLIST without power pins, may be gzipped
#
# Where the models are (the defaults are those of the container):
#   PDK    /foss/pdks/ihp-sg13g2/libs.ref
#   LIB    $PDK/ez130_8t/lib/ez130_8t_ss_1p08v_125c.lib.gz     functions of the cells
#   CELLS  $PDK/ez130_8t/verilog/ez130_8t.v                    compared with these functions
#   SRAM   $PDK/sg13g2_sram/verilog                            directory of the SRAM models
# SEEDS (5) power-up values per test, FAULTS (60) gates to spoil, JOBS at a time.
# FFS: how many flip-flops the netlist must have; without it the number is only reported.
# EXTRA: more Verilog files, if the netlist is only a part of npu_top.
#
# Two models are built:
#   pdk    the netlist as it is, with the SRAM model of the PDK: every test with every seed
#   own    with gls_sram.sv, which is stricter, and with switches that spoil one gate each:
#          every test without a fault; then every fault must be noticed by some test
# OUTDIR gets summary.txt and the logs. Exit code 0 only if everything is as it must be:
# every test passes, no cell differs, 6 SRAMs, and at least MIN_CAUGHT (80) % of the faults are
# noticed. Not all can be: some gates only matter when nobody looks at the value, for example
# what a register holds after its last use. Those not noticed are listed, to be looked at.
set -u
[ $# -eq 2 ] || { sed -n '2,/^set -u/p' "$0" | grep '^#'; exit 1; }
TB=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$TB/../.." && pwd); NET=$(realpath "$1"); mkdir -p "$2"; OUT=$(cd "$2" && pwd)
PDK=${PDK:-/foss/pdks/ihp-sg13g2/libs.ref}
LIB=${LIB:-$PDK/ez130_8t/lib/ez130_8t_ss_1p08v_125c.lib.gz}; CELLS=${CELLS:-$PDK/ez130_8t/verilog/ez130_8t.v}
SRAM=${SRAM:-$PDK/sg13g2_sram/verilog}; M=RM_IHPSG13_1P
SEEDS=${SEEDS:-5}; FAULTS=${FAULTS:-60}; MIN_CAUGHT=${MIN_CAUGHT:-80}; JOBS=${JOBS:-$(nproc)}; EXTRA=${EXTRA:-}; FFS=${FFS:-}
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
rm -rf "$OUT/logs" "$OUT/summary.txt"; mkdir -p "$OUT/logs" "$W/res"
export PYTHONDONTWRITEBYTECODE=1 W OUT TB
SRAMS="$SRAM/${M}_core_behavioral_bm_bist.v $SRAM/${M}_1024x64_c2_bm_bist.v"
for f in "$NET" "$LIB" "$CELLS" $SRAMS $EXTRA; do [ -f "$f" ] || { echo "missing: $f"; exit 1; }; done
for t in verilator iverilog python3; do command -v $t > /dev/null || { echo "missing: $t"; exit 1; }; done
say() { echo "$*" | tee -a "$OUT/summary.txt"; }
say "# $(date -u +%FT%TZ) $(verilator --version)"
say "# testbench: commit $(git -C "$ROOT" log -1 --format=%h -- npu_v0/tb 2> /dev/null || echo unknown)"
(sha256sum "$NET" "$LIB" "$CELLS" $SRAMS $EXTRA "$TB"/{run_gls.sh,gls_cells.py,gls_sram.sv,mem_model.sv,tb_npu.sv,npu_files.py} | sed 's/^/# /') | tee -a "$OUT/summary.txt"

# ---- models of the cells, and the data ----
python3 "$TB/gls_cells.py" "$NET" "$LIB" "$W/net.v" > "$OUT/logs/netlist.log" 2>&1 &&
python3 "$TB/gls_cells.py" "$NET" "$LIB" "$W/net_faults.v" "$FAULTS" > "$OUT/logs/faults.log" 2>&1 &&
python3 "$TB/gls_cells.py" --check "$NET" "$LIB" "$W/check.v" &&
python3 "$TB/npu_files.py" "$W/files" > "$OUT/logs/npu_files.log" 2>&1 || { tail -3 "$OUT"/logs/*.log; echo "BAD  preparation"; exit 1; }
count=$(tail -1 "$OUT/logs/netlist.log"); r=OK
[ -z "$FFS" ] || [[ $count == *" $FFS flip-flops"* ]] || r=BAD
[ -n "$EXTRA" ] || [[ $count == *", 6 SRAMs"* ]] || r=BAD
echo "$r $count" > "$W/res/0_netlist"
iverilog -g2012 -s cell_check -o "$W/check" "$W/check.v" "$CELLS" > "$OUT/logs/cells.log" 2>&1; vvp "$W/check" >> "$OUT/logs/cells.log" 2>&1
last=$(grep -E '^(PASS|FAIL): ' "$OUT/logs/cells.log" | tail -1)
case "$last" in PASS*) r=OK ;; *) r=BAD ;; esac
echo "$r cells compared with the library: ${last:-no verdict}" > "$W/res/0_cells"

# ---- build ----
build() {  # name netlist further arguments...
  local name=$1 net=$2 s=$SECONDS; shift 2
  verilator --binary --timing -O3 -j "$(( (JOBS + 1) / 2 ))" --x-initial unique --x-assign unique -CFLAGS -O1 -Wno-fatal -Wno-lint -Wno-style \
    -Wno-UNOPTFLAT -Wno-MULTIDRIVEN --top-module tb_npu +define+GLS +define+SYNTHESIS -Mdir "$W/$name" -o sim \
    "$@" "$TB/gls_sram.sv" $EXTRA "$net" "$TB/mem_model.sv" "$TB/tb_npu.sv" > "$OUT/logs/build_$name.log" 2>&1
  [ -x "$W/$name/sim" ] && say "model $name: built in $((SECONDS - s)) s" || say "BAD  model $name does not build: logs/build_$name.log"
}
free=$(awk '/MemAvailable/{print int($2 / 1048576)}' /proc/meminfo)
build pdk "$W/net.v" +define+FUNCTIONAL +define+PDK_SRAM $SRAMS &
[ "$free" -ge 8 ] || wait                   # one after the other if the memory is short
build own "$W/net_faults.v" & wait
[ -x "$W/pdk/sim" ] && [ -x "$W/own/sim" ] || exit 1

# ---- run ----
sim() {  # model log seed test arguments...
  local m=$1 log=$2 seed=$3; shift 3
  timeout 3000 "$W/$m/sim" +verilator+rand+reset+2 "+verilator+seed+$seed" "+dir=$W/files" "$@" 2>&1 | grep -v '^- ' > "$log"
  grep -E '^(PASS|FAIL): ' "$log" | tail -1
}
args() {  # of a test
  case $1 in
    regs)   echo "+test=regs +base=FFFC0000" ;;
    rand1)  echo "+test=rand +layers=1 +base=33300000" ;;
    rand2)  echo "+test=rand +layers=2 +lat=6 +slow=40 +base=CCCC0000" ;;
    stop)   echo "+test=stop +lat=5 +base=AAA80000" ;;
    images) echo "+test=images +steady=201608" ;;
    slow)   echo "+test=images +lat=10 +slow=40 +base=55540000" ;;
    cpu)    echo "+test=cpu +lat=5" ;;
    error)  echo "+test=error +lat=5" ;;
    clear)  echo "+test=clear +images=4 +lat=9 +slow=70" ;;
  esac
}
TESTS="regs stop rand1 rand2 images slow cpu error clear"
good() {  # model test seed
  local v; v=$(sim "$1" "$OUT/logs/$1_$2_seed$3.log" "$3" $(args "$2"))
  case "$v" in PASS*) echo "OK   $1 $2 seed $3: $v" ;; *) echo "BAD  $1 $2 seed $3: ${v:-no verdict}" ;; esac > "$W/res/1_$1_$2_$3"
}
fault() {  # number: the quick tests first, until one fails
  local v t
  for t in $TESTS; do
    v=$(sim own "$W/fault_$1.log" 1 $(args "$t") "+fault=$1")
    case "$v" in FAIL*) echo "caught by $t: $(sed -n "s/^fault $1: //p" "$OUT/logs/faults.log")" > "$W/res/fault_$1"; return ;; esac
  done
  echo "NOT CAUGHT: $(sed -n "s/^fault $1: //p" "$OUT/logs/faults.log")" > "$W/res/fault_$1"
}
export -f sim args good fault; export TESTS
start=$SECONDS
{
  for t in $TESTS; do for s in $(seq "$SEEDS"); do echo "good pdk $t $s"; done; echo "good own $t 1"; done
  for n in $(seq "$FAULTS"); do echo "fault $n"; done
} | xargs -P "$JOBS" -I{} bash -c '{}'
say "all simulations: $((SECONDS - start)) s"

# ---- verdict ----
cat "$W"/res/[01]_* | tee -a "$OUT/summary.txt"
for n in $(seq "$FAULTS"); do echo "fault $n: $(cat "$W/res/fault_$n")"; done > "$OUT/logs/faults.log"
caught=$(grep -c ': caught by' "$OUT/logs/faults.log"); grep 'NOT CAUGHT' "$OUT/logs/faults.log" | tee -a "$OUT/summary.txt"
r=OK; [ $((caught * 100)) -ge $((FAULTS * MIN_CAUGHT)) ] && [ "$FAULTS" -gt 0 ] || r=BAD
say "$r   $caught of $FAULTS spoiled gates were noticed (at least $MIN_CAUGHT %)"
want=$(( 2 + $(wc -w <<< "$TESTS") * (SEEDS + 1) ))
if [ "$(ls "$W"/res/[01]_* | wc -l)" -eq "$want" ] && [ "$SEEDS" -gt 0 ] && ! grep -q '^BAD' "$OUT/summary.txt"
then say "GATE LEVEL PASS"; else say "GATE LEVEL FAIL"; exit 1; fi
