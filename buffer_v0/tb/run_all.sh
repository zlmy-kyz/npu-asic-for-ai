#!/usr/bin/env bash
# Hand-over check of the buffer RTL: lint, B1-B10, mistakes of the testbench,
# mutants. Exit code 0 only if everything is as it must be. Logs go to tb/logs/,
# the verdict to tb/logs/summary.txt.   usage: tb/run_all.sh [parallel jobs]
# Default: 3/4 of the CPU threads, 400 MB of free memory per job, at least 6.
set -u
TB=$(cd "$(dirname "$0")" && pwd); BUF=$(dirname "$TB"); RTL=$BUF/rtl; ARRAY=$(dirname "$BUF")/array_v0
cpu=$(( $(nproc) * 3 / 4 )); mem=$(( $(awk '/MemAvailable/{print $2}' /proc/meminfo) / 409600 ))
JOBS=$(( cpu < mem ? cpu : mem )); JOBS=${1:-$(( JOBS > 6 ? JOBS : 6 ))}
LOGS=$TB/logs; W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
rm -rf "$LOGS"; mkdir -p "$LOGS" "$W/res" "$W/build"
# Work on a copy inside Linux: reading from a Windows drive is slow, and an edit
# during the run cannot mix two versions.
mkdir -p "$W/src/buffer_v0" "$W/src/array_v0"
cp -rp "$BUF/rtl" "$BUF/tb" "$BUF/calc" "$W/src/buffer_v0"; cp -rp "$ARRAY/rtl" "$ARRAY/tb" "$W/src/array_v0"
BUF=$W/src/buffer_v0; TB=$BUF/tb; RTL=$BUF/rtl; ARRAY=$W/src/array_v0
export TB BUF RTL ARRAY LOGS W
export PYTHONDONTWRITEBYTECODE=1

lint() {  # name verilator-arguments...
  local name=$1; shift
  if verilator --lint-only -Wall --top-module npu_buf "$@" "$RTL"/sram_1024x64.sv "$RTL"/npu_buf.sv \
      > "$LOGS/$name.log" 2>&1 && ! grep -q '%Warning' "$LOGS/$name.log"
  then echo "OK   $name: 0 warnings"; else echo "BAD  $name: see logs/$name.log"; fi > "$W/res/$name"
}
build() {  # name make-arguments...
  local name=$1; shift
  mkdir "$W/build/$name"; cp -p "$TB"/*.py "$TB"/*.sv "$TB"/Makefile "$W/build/$name"
  (cd "$W/build/$name" && MAKEFLAGS=-j6 make BUF="$BUF" "$@" sim_build/Vtop) > "$LOGS/build_$name.log" 2>&1
}
verdict() {  # name expectation(pass | test that must fail)
  local sum fails
  sum=$(grep -oE 'TESTS=[0-9]+ PASS=[0-9]+ FAIL=[0-9]+ SKIP=[0-9]+' "$LOGS/$1.log" | tail -1)
  fails=$(grep -oE 'test_buf\.b[0-9]+[a-z0-9_]* +FAIL' "$LOGS/$1.log" | grep -oE '\.b[0-9]+' | tr -d . | tr b B | sort -u | xargs)
  # no summary line = it did not build or crashed: that is never a "caught"
  if [ -z "$sum" ]; then echo "BAD  $1: no test summary"
  elif [ "$2" = pass ] && [[ $sum == *" FAIL=0 "* && $sum != *" PASS=0 "* ]]; then echo "OK   $1: $sum"
  elif [[ " $fails " == *" ${2^} "* ]]; then echo "OK   $1: caught by $fails"
  else echo "BAD  $1: $sum, failed: ${fails:-none}, expected: $2"; fi > "$W/res/$1"
}
sim() {  # name expectation build make-arguments...
  local name=$1 want=$2 from=$3; shift 3
  mkdir "$W/$name"; cp -al "$W/build/$from/." "$W/$name"
  (cd "$W/$name" && timeout 600 make BUF="$BUF" "$@") > "$LOGS/$name.log" 2>&1
  verdict "$name" "$want"
}
# Compiler wrapper: the run-time library of Verilator is the same in every build,
# so the mutants take the objects of the first build (saves half of the compile time).
cat > "$W/cxx.sh" <<'EOS'
#!/bin/sh
for a; do case $a in */verilator/include/verilated*.cpp)
  o=$W/build/wb2/sim_build/$(basename "$a" .cpp).o; [ -f "$o" ] && exec cp "$o" . ;; esac; done
exec "$@"
EOS
chmod +x "$W/cxx.sh"
mut() {  # name expected-test make-arguments...
  local name=$1 want=$2; shift 2
  [ $# = 0 ] && set -- WB=2 TESTS="$want" LAYERS=conv1,s2_1x1,fc   # only the test that has to notice it
  # calc/ and the array come from the repository, rtl/ and tb/ from the mutant
  (cd "$W/mut/$name/tb" && OBJCACHE=$W/cxx.sh timeout 600 make BUF="$BUF" RTL_DIR="$W/mut/$name/rtl" "$@") > "$LOGS/mut_$name.log" 2>&1
  verdict "mut_$name" "$want"
  rm -rf "$W/mut/$name"
}
export -f lint build verdict sim mut

python3 "$TB/mutants.py" "$BUF" "$W/mut" || exit 1
{ echo "build wb2 WB=2"; echo "build wb10 WB=10"; echo "build macro WB=2 MACRO=1"; } | xargs -P 3 -I{} bash -c '{}'
{
  # the long ones first
  echo "sim b05 pass wb2 WB=2 TESTS=b05"
  echo "sim tb_pool_on_next_image b05 wb2 WB=2 TESTS=b05 BREAK=pool_on_next_image"
  for l in s1_a s1_b s2_b s3_b s2_a,s3_a conv1,s2_1x1,s3_1x1,fc; do
    echo "sim b04_${l//,/_} pass wb2 WB=2 TESTS=b04 LAYERS=$l"
    echo "sim b10_${l//,/_} pass wb10 WB=10 TESTS=b10 LAYERS=$l"
  done
  while read -r name args; do echo "mut $name $args"; done < <(python3 "$TB/mutants.py" --list)
  echo "sim tb_item_late b04 wb2 WB=2 TESTS=b04 BREAK=item_late LAYERS=conv1"
  echo "sim tb_shortcut_late b04 wb2 WB=2 TESTS=b04 BREAK=shortcut_late LAYERS=s2_b"
  echo "sim tb_output_in_input_bank b04 wb2 WB=2 TESTS=b04 BREAK=output_in_input_bank LAYERS=s2_a"
  for s in 1 2 3 4 5 6; do echo "sim b09_seed$s pass wb2 WB=2 TESTS=b09 SEED=$s COUNT=30"; done
  for t in b01 b02 b03 b06 b07 b08; do echo "sim $t pass wb2 WB=2 TESTS=$t"; done
  echo "sim wb10_ports pass wb10 WB=10 TESTS=b01,b02,b03"
  echo "sim wb10_work pass wb10 WB=10 TESTS=b06,b07,b08,b09"
  echo "sim macro pass macro WB=2 MACRO=1 TESTS=b01,b02,b04,b06 LAYERS=conv1,fc"
  echo "lint lint_wb2 -GWB=2"
  echo "lint lint_wb10 -GWB=10"
  echo "lint lint_wb2_macro -GWB=2 +define+SYNTHESIS $TB/RM_IHPSG13_1P_1024x64_c2_bm_bist.sv"
  echo "lint lint_wb10_macro -GWB=10 +define+SYNTHESIS $TB/RM_IHPSG13_1P_1024x64_c2_bm_bist.sv"
} | xargs -P "$JOBS" -I{} bash -c '{}'

{ verilator --version; echo "cocotb $(cocotb-config --version)"; cat "$W"/res/*; } | tee "$LOGS/summary.txt"
grep -h 'steady state' "$LOGS/b05.log" | grep -oE 'steady.*'
[ "$(ls "$W/res" | wc -l)" -ge 40 ] && ! grep -q '^BAD' "$LOGS/summary.txt"
