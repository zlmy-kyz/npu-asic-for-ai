#!/usr/bin/env bash
# Check of the RTL in npu_v0/rtl: lint; post-processing, controller, DMA and registers
# alone; with the real buffer and array; the whole chip through its ports on the official
# ResNet-8; mutants.
# Exit code 0 only if everything is as it must be. Logs go to tb/logs/, the verdict to tb/logs/summary.txt.
# usage: tb/run_all.sh [parallel jobs]      about a minute
set -u
TB=$(cd "$(dirname "$0")" && pwd); NPU=$(dirname "$TB"); ROOT=$(dirname "$NPU")
cpu=$(( $(nproc) * 7 / 8 )); mem=$(( $(awk '/MemAvailable/{print $2}' /proc/meminfo) / 409600 ))
JOBS=$(( cpu < mem ? cpu : mem )); JOBS=${1:-$(( JOBS > 4 ? JOBS : 4 ))}
LOGS=$TB/logs; W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
rm -rf "$LOGS"; mkdir -p "$LOGS" "$W/res" "$W/vec" "$W/build" "$W/buffer_v0" "$W/array_v0"
# Work on a copy inside Linux: a Windows drive is slow, and an edit during the run
# cannot mix two versions. buffer_v0 and array_v0 are only read.
cp -rp "$NPU" "$W/npu_v0"
rm -rf "$W/npu_v0/build"
cp -rp "$ROOT/buffer_v0/rtl" "$ROOT/buffer_v0/tb" "$ROOT/buffer_v0/calc" "$W/buffer_v0"
cp -rp "$ROOT/array_v0/rtl" "$ROOT/array_v0/tb" "$W/array_v0"
export RTL=$W/npu_v0/rtl TB=$W/npu_v0/tb BUF=$W/buffer_v0 ARRAY=$W/array_v0 LOGS W
export PYTHONDONTWRITEBYTECODE=1 SRAM=$W/buffer_v0/rtl/sram_1024x64.sv FPGA=$W/npu_v0/rtl_var/fpga

lint() {  # name files...
  local name=$1; shift
  if verilator --lint-only -Wall --top-module "$@" > "$LOGS/$name.log" 2>&1 && ! grep -q '%Warning' "$LOGS/$name.log"
  then echo "OK   $name: 0 warnings"; else echo "BAD  $name: see logs/$name.log"; fi > "$W/res/$name"
}
# Compiler wrapper: the run-time library of Verilator is the same in every build, so
# the mutants take its objects from the first one.
cat > "$W/cxx.sh" <<'EOS'
#!/bin/sh
for a; do case $a in */verilator/include/verilated*.cpp)
  o=$W/build/pp/$(basename "$a" .cpp).o; [ -f "$o" ] && exec cp "$o" . ;; esac; done
exec "$@"
EOS
chmod +x "$W/cxx.sh"
build() {  # name testbench verilator-arguments and files...
  local name=$1 top=$2; shift 2
  verilator --binary -O3 -j 2 --assert --x-initial unique --x-assign unique -Wno-fatal --top-module "$top" \
    -Mdir "$W/build/$name" "$@" "$TB/$top.sv" -o sim > "$W/build/$name.log" 2>&1 ||
    cp "$W/build/$name.log" "$LOGS/build_$name.log"
}
build_pp()   { build "$1" tb_pp "$2/pp_lane.sv" "$2/npu_pp.sv" "$TB/npu_pp_sva.sv"; }                       # name rtl-directory
build_ctrl() { build "$1" tb_ctrl "-GWB=$3" "$2/layer_cfg.sv" "$2/out_walk.sv" "$2/ar_gen.sv" "$2/npu_ctrl.sv" "$TB/ctrl_dut.sv"; }                      # name rtl-directory WB
build_dma()  { build "$1" tb_dma "-GWB=$3" "$2/npu_dma.sv" "$TB/npu_dma_sva.sv" "$TB/mem_model.sv"; }          # name rtl-directory WB
build_axi()  {                                                                                              # name directory-of-npu_axi.sv
  build "$1" tb_dma +define+AXI "$RTL/npu_dma.sv" "$2/npu_axi.sv" "$TB/npu_dma_sva.sv" "$TB/axi_mem.sv"
}
build_board() {                                                                                             # name WB
  build "$1" tb_npu +define+AXI "-GWB=$2" "$ARRAY"/rtl/*.sv "$ARRAY/tb/pe_array_sva.sv" "$BUF/rtl/npu_buf.sv" "$BUF/tb/npu_buf_sva.sv" \
    "$FPGA"/*.sv "$FPGA/npu_pynq.v" "$RTL"/*.sv "$TB/npu_pp_sva.sv" "$TB/npu_dma_sva.sv" "$TB/axi_mem.sv"
}
build_npu()  {                                                                                              # name rtl-directory WB sram-shell
  build "$1" tb_npu "-GWB=$3" "$ARRAY"/rtl/*.sv "$ARRAY/tb/pe_array_sva.sv" "$BUF/rtl/npu_buf.sv" "$4" "$BUF/tb/npu_buf_sva.sv" \
    "$2"/*.sv "$TB/npu_pp_sva.sv" "$TB/npu_dma_sva.sv" "$TB/mem_model.sv"
}
build_gls()  {                                                                                              # name rtl-directory; the testbench for a netlist, with the RTL
  build "$1" tb_npu +define+GLS +define+SYNTHESIS "$TB/gls_sram.sv" "$ARRAY"/rtl/*.sv "$BUF/rtl/npu_buf.sv" "$SRAM" "$2"/*.sv "$TB/mem_model.sv"
}
build_regs() { build "$1" tb_regs "$2/npu_regs.sv"; }                                                        # name rtl-directory
build_sys()  {                                                                                              # name verilator-arguments
  build "$1" tb_sys "${@:2}" "$ARRAY"/rtl/*.sv "$ARRAY/tb/pe_array_sva.sv" "$BUF"/rtl/*.sv "$BUF/tb/npu_buf_sva.sv" \
    "$RTL"/{layer_cfg,out_walk,ar_gen,npu_ctrl,pp_lane,npu_pp}.sv "$TB/npu_pp_sva.sv" "$TB/ctrl_dut.sv"
}
vec() {  # name generator arguments...
  local name=$1 gen=$2; shift 2
  python3 "$TB/$gen.py" "${@:1:2}" "$W/vec/$name" "${@:3}" > "$LOGS/vec_$name.log" 2>&1
}
play() {  # name expectation(pass|caught) build simulation-arguments...
  local name=$1 want=$2 last sim=$W/build/$3/sim; shift 3
  timeout 300 "$sim" +verilator+rand+reset+2 +verilator+seed+7 "$@" 2>&1 | grep -v '^- ' > "$LOGS/$name.log"
  last=$(grep -E '^(PASS|FAIL): ' "$LOGS/$name.log" | tail -1)
  # no verdict line = it did not build or crashed: that is never a "caught"
  case "$want:$last" in
    pass:PASS*)   echo "OK   $name: $last" ;;
    caught:FAIL*) echo "OK   $name: caught by ${1##*/}: $(head -1 "$LOGS/$name.log")" ;;
    *)            echo "BAD  $name: wanted $want, got: ${last:-no verdict}" ;;
  esac > "$W/res/$name"
}
mut() {  # name test
  export OBJCACHE=$W/cxx.sh MAKEFLAGS="OPT_FAST=-O1 OPT_SLOW=-O0"
  case $2 in
    random|pool|reset) build_pp "mut_$1" "$W/mut/$1" ;;
    dma)               build_dma "mut_$1" "$W/mut/$1" 2 ;;
    regs)              build_regs "mut_$1" "$W/mut/$1" ;;
    axi)               build_axi "mut_$1" "$W/mut/$1" ;;
    npu_*)             build_npu "mut_$1" "$W/mut/$1" 2 "$SRAM" ;;
    nets1)             build_ctrl "mut_$1" "$W/mut/$1" 3 ;;
    nets2|ctrl_reset)  build_ctrl "mut_$1" "$W/mut/$1" 10 ;;
    *)                 build_ctrl "mut_$1" "$W/mut/$1" 2 ;;
  esac
  case $2 in
    dma|axi) play "mut_$1" caught "mut_$1" +iter=250 ;;
    regs)  play "mut_$1" caught "mut_$1" +n=60000 ;;
    npu_*) play "mut_$1" caught "mut_$1" "+dir=$W/files" "+test=${2#npu_}" +images=8 +lat=9 +slow=70 ;;
    *)     play "mut_$1" caught "mut_$1" "+vec=$W/vec/small_$2" ;;
  esac
  rm -rf "$W/build/mut_$1"
}
mut_gls() {  # name test-arguments...            the same from outside only, as in run_gls.sh
  export OBJCACHE=$W/cxx.sh MAKEFLAGS="OPT_FAST=-O1 OPT_SLOW=-O0"
  build_gls "gls_$1" "$W/mut/$1"
  play "gls_$1" caught "gls_$1" "+dir=$W/files" "${@:2}"
  rm -rf "$W/build/gls_$1"
}
build_prog() {                                                                                              # the ARM program on the RTL, cocotb
  python3 "$W/npu_v0/board/pack.py" "$W/board" > "$LOGS/pack.log" 2>&1
  mkdir "$W/prog"; cd "$W/prog" || return
  MAKEFLAGS=-j6 make -f "$TB/board.mk" ROOT="$W" PROGRAM="$W/npu_v0/board" BOARD="$W/board" sim_build/Vtop > "$W/build/prog.log" 2>&1 ||
    cp "$W/build/prog.log" "$LOGS/build_prog.log"
}
prog() {  # name expectation(pass | caught) directory-of-npu.py test(or all)
  local sum d=$W/run_$1
  mkdir "$d"; cp -al "$W/prog/." "$d"; [ "$4" = all ] || export COCOTB_TEST_FILTER=$4
  (cd "$d" && timeout 200 make -f "$TB/board.mk" ROOT="$W" PROGRAM="$3" BOARD="$W/board") > "$LOGS/$1.log" 2>&1
  sum=$(grep -oE 'TESTS=[0-9]+ PASS=[0-9]+ FAIL=[0-9]+ SKIP=[0-9]+' "$LOGS/$1.log" | tail -1)
  case "$2:$sum" in
    pass:*"FAIL=0"*)    [[ $sum == *" PASS=0 "* ]] && echo "BAD  $1: $sum" || echo "OK   $1: $sum" ;;
    caught:*"FAIL=1"*)  echo "OK   $1: caught by $4: $(grep -m1 -E 'expected \[|STOPPED|^ *(npu\.)?NpuError|AssertionError' "$LOGS/$1.log" | cut -c1-120)" ;;
    *)                  echo "BAD  $1: wanted $2, got: ${sum:-no summary}" ;;
  esac > "$W/res/$1"
  rm -rf "$d"
}
npu_files() { python3 "$TB/npu_files.py" "$W/files" > "$LOGS/npu_files.log" 2>&1; }
one() { vec "$1" "${@:3}"; play "$1" pass "$2" "+vec=$W/vec/$1"; rm -f "$W/vec/$1"; }
bad() { vec "$1" "${@:3}"; play "$1" caught "$2" "+vec=$W/vec/$1"; rm -f "$W/vec/$1"; }
export -f mut_gls build_gls lint build build_pp build_ctrl build_dma build_axi build_board build_npu build_regs build_sys vec play mut one bad npu_files build_prog prog

python3 "$TB/mutants.py" "$RTL" "$W/mut" || exit 1
python3 "$TB/mutants.py" --programs "$W/npu_v0/board" "$W/mut_prog" || exit 1
CTRL="$RTL/layer_cfg.sv $RTL/out_walk.sv $RTL/ar_gen.sv $RTL/npu_ctrl.sv"
{
  for w in 2 10; do echo "build_npu npu$w $RTL $w $SRAM"; done
  for w in 2 10; do echo "build_board board$w $w"; done
  echo "build_gls gls $RTL"
  echo "build_axi axi $FPGA"
  echo "build_regs regs $RTL"
  echo "lint lint_npu_regs npu_regs $RTL/npu_regs.sv"
  ALL="$ARRAY/rtl/*.sv $BUF/rtl/npu_buf.sv $RTL/*.sv"
  for w in 2 3 10; do echo "lint lint_npu_top_wb$w npu_top -GWB=$w $ALL $SRAM"; done
  echo "lint lint_npu_axi npu_axi $FPGA/npu_axi.sv"
  echo "lint lint_npu_pynq npu_pynq $ALL $FPGA/*.sv $FPGA/npu_pynq.v"
  for w in 2 3 10; do echo "build_dma dma$w $RTL $w"; echo "lint lint_npu_dma_wb$w npu_dma -GWB=$w $RTL/npu_dma.sv"; done
  echo "build_prog"
  echo "npu_files"
  echo "build_sys sys"
  echo "build_sys sys_ctrl +define+CTRL"
  echo "build_pp pp $RTL"
  for w in 2 3 10; do echo "build_ctrl ctrl$w $RTL $w"; echo "lint lint_npu_ctrl_wb$w npu_ctrl -GWB=$w $CTRL"; done
  echo "lint lint_npu_pp npu_pp $RTL/pp_lane.sv $RTL/npu_pp.sv"
  echo "vec small_random pp_vectors random 11 8000"
  echo "vec small_pool pp_vectors pool 12 300"
  echo "vec small_reset pp_vectors reset 13 6000"
  for s in 0 1 2; do echo "vec small_nets$s sys_trace nets $s"; done
  echo "vec small_resnet8 sys_trace resnet8 0"
  echo "vec small_ctrl_reset sys_trace cuts 2"
} | xargs -P "$JOBS" -I{} bash -c '{}'
{
  for s in 1 2 3 4; do echo "one pp_random$s pp pp_vectors random $s 45000"; done
  echo "one pp_pool pp pp_vectors pool 5 0"
  echo "one pp_reset pp pp_vectors reset 6 40000"
  # controller alone: seed % 3 gives the number of weight banks, see net_wb()
  for s in 3 6 9 12; do echo "one ctrl_nets$s ctrl2 sys_trace nets $s"; done
  for s in 4 7 10;   do echo "one ctrl_nets$s ctrl3 sys_trace nets $s"; done
  for s in 5 8 11;   do echo "one ctrl_nets$s ctrl10 sys_trace nets $s"; done
  echo "one ctrl_reset ctrl10 sys_trace cuts 14"
  # DMA alone; registers alone
  for s in 1 2; do for w in 2 3 10; do echo "play dma_wb${w}_seed$s pass dma$w +iter=1200 +verilator+seed+$s"; done; done
  for s in 1 2 3; do echo "play regs_seed$s pass regs +n=300000 +verilator+seed+$s"; done
  # the whole chip through its ports
  N="+dir=$W/files"
  echo "play npu_images           pass npu2 $N +test=images +steady=201608"
  echo "play npu_images_lat30     pass npu2 $N +test=images +lat=30"
  echo "play npu_images_slow      pass npu2 $N +test=images +lat=10 +slow=40"
  echo "play npu_images_resident  pass npu10 $N +test=images +resident +steady=200980"
  echo "play npu_stop             pass npu2 $N +test=stop +lat=5"
  echo "play npu_stop_resident    pass npu10 $N +test=stop +resident"
  echo "play npu_cpu              pass npu2 $N +test=cpu +lat=5"
  echo "play npu_error            pass npu2 $N +test=error +lat=5"
  echo "play npu_error_resident   pass npu10 $N +test=error +resident +lat=3"
  echo "play npu_regs             pass npu2 $N +test=regs"
  for k in 1 2; do echo "play npu_rand$k            pass npu2 $N +test=rand +layers=$k +lat=5 +slow=50"; done
  # the testbench for a netlist (run_gls.sh looks only at the ports): right with the RTL, and it notices mistakes
  echo "play gls_regs             pass gls $N +test=regs +base=FFFC0000"
  echo "play gls_rand1            pass gls $N +test=rand +layers=1 +base=33300000"
  echo "play gls_rand2            pass gls $N +test=rand +layers=2 +lat=6 +slow=40 +base=CCCC0000"
  echo "play gls_stop             pass gls $N +test=stop +lat=5 +base=AAA80000"
  echo "play gls_images           pass gls $N +test=images +steady=201608"
  echo "play gls_slow             pass gls $N +test=images +lat=10 +slow=40 +base=55540000"
  echo "play gls_cpu              pass gls $N +test=cpu +lat=5"
  echo "play gls_error            pass gls $N +test=error +lat=5"
  echo "play gls_clear            pass gls $N +test=clear +images=4 +lat=9 +slow=70"
  echo "mut_gls r7_takes_writes_for_others +test=regs"
  echo "mut_gls x7_second_rounding_of_shortcut +test=rand +layers=1"
  echo "mut_gls c4_right_edge_not_padded +test=stop +lat=5"
  echo "mut_gls d2_image_place_not_free +test=images"
  echo "mut_gls y4_run_ignored +test=cpu +lat=5"
  echo "mut_gls d8_magic_not_checked +test=error +lat=5"
  echo "mut_gls t1_controller_not_cleared +test=clear +images=4 +lat=9 +slow=70"
  # the block for the FPGA: its own SRAM shell, AXI port
  for s in 1 2; do echo "play axi_dma_seed$s pass axi +iter=1000 +verilator+seed+$s"; done
  echo "play board_images         pass board2 $N +test=images"
  echo "play board_images_lat30   pass board2 $N +test=images +lat=30 +slow=80"
  echo "play board_images_resident pass board10 $N +test=images +resident +lat=12"
  echo "play board_stop           pass board2 $N +test=stop +lat=12"
  echo "play board_cpu            pass board2 $N +test=cpu"
  echo "play board_error          pass board2 $N +test=error +lat=7"
  for s in 1 2; do echo "play board_clear$s pass board2 $N +test=clear +images=6 +lat=20 +verilator+seed+$s"; done
  for s in 1 2 3; do echo "play npu_clear$s pass npu2 $N +test=clear +images=4 +lat=9 +slow=70 +verilator+seed+$s"; done
  # the program for the ARM
  echo "prog program pass $W/npu_v0/board all"
  while read -r name test; do echo "prog $name caught $W/mut_prog/$name $test"; done < <(python3 "$TB/mutants.py" --programs)
  # buffer + array + post-processing, controller played; then with the real controller
  for i in 0 1; do echo "one sys_resnet8_$i sys sys_trace resnet8 $i"; done
  for s in 1 2; do echo "one sys_layers$s sys sys_trace layers $s"; done
  for i in 0 1 2 3 4 5; do echo "one sys_ctrl_resnet8_$i sys_ctrl sys_trace resnet8 $i"; done
  for s in 3 4 5 6; do echo "one sys_ctrl_layers$s sys_ctrl sys_trace layers $s"; done
  echo "play tb_steady caught npu2 $N +test=images +steady=201594"
  for b in lost_pixels late_parameters; do echo "bad tb_$b sys sys_trace resnet8 0 $b"; done
  python3 "$TB/mutants.py" --list | sed 's/^/mut /'
} | xargs -P "$JOBS" -I{} bash -c '{}'

{ verilator --version; cat "$W"/res/*; } | tee "$LOGS/summary.txt"
want=$(( 19 + 13 + 6 + 11 + 6 + 3 + 12 + 10 + 1 + $(python3 "$TB/mutants.py" --programs | wc -l) + 4 + 10 + 3 + $(python3 "$TB/mutants.py" --list | wc -l) ))
[ "$(ls "$W/res" | wc -l)" -eq "$want" ] && ! grep -q '^BAD' "$LOGS/summary.txt"
