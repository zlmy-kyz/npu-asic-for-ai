#!/usr/bin/env bash
# Hand-over check of the RTL: lint, A1-A10, mutants. Exit code 0 only if
# everything is as it must be. Logs go to tb/logs/, the verdict to
# tb/logs/summary.txt.   usage: tb/run_all.sh [parallel jobs]
# Default: 3/4 of the CPU threads, 400 MB of free memory per job, at least 6.
set -u
TB=$(cd "$(dirname "$0")" && pwd); ROOT=$(dirname "$TB"); RTL=$ROOT/rtl
cpu=$(( $(nproc) * 3 / 4 )); mem=$(( $(awk '/MemAvailable/{print $2}' /proc/meminfo) / 409600 ))
JOBS=$(( cpu < mem ? cpu : mem )); JOBS=${1:-$(( JOBS > 6 ? JOBS : 6 ))}
LOGS=$TB/logs; W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
rm -rf "$LOGS"; mkdir -p "$LOGS" "$W/res"
export TB RTL ROOT LOGS W

lint() {  # name N pe_os
  if verilator --lint-only -Wall -GN="$2" --top-module pe_array "$3" "$RTL"/skew_dly.sv \
      "$RTL"/skew_dly_rst.sv "$RTL"/drain_ctrl.sv "$RTL"/pe_array.sv > "$LOGS/$1.log" 2>&1 \
      && ! grep -q '%Warning' "$LOGS/$1.log"
  then echo "OK   $1: 0 warnings"; else echo "BAD  $1: see logs/$1.log"; fi > "$W/res/$1"
}
sim() {  # name expectation(pass|caught) make-arguments...
  local name=$1 want=$2; shift 2
  mkdir "$W/$name"; cp "$TB"/*.py "$TB"/*.sv "$TB"/Makefile "$W/$name"
  (cd "$W/$name" && timeout 600 make "$@") > "$LOGS/$name.log" 2>&1
  local sum fails
  sum=$(grep -oE 'TESTS=[0-9]+ PASS=[0-9]+ FAIL=[0-9]+ SKIP=[0-9]+' "$LOGS/$name.log" | tail -1)
  fails=$(grep -oE 'test_array\.a[0-9]+[a-z0-9_]* +FAIL' "$LOGS/$name.log" | grep -oE '\.a[0-9]+' | tr -d . | tr 'a' 'A' | xargs)
  # no summary line = it did not build or crashed: that is never a "caught"
  if [ -z "$sum" ]; then echo "BAD  $name: no test summary"
  elif [ "$want" = pass ] && [[ $sum == *" FAIL=0 "* ]]; then echo "OK   $name: $sum"
  elif [ "$want" = caught ] && [ -n "$fails" ]; then echo "OK   $name: caught by $fails"
  else echo "BAD  $name: $sum"; fi > "$W/res/$name"
}
export -f lint sim

python3 "$TB/mutants.py" "$RTL" "$W/mut" || exit 1
{
  for n in 2 3 8; do echo "lint lint_n$n $n $RTL/pe_os.sv"; done
  echo "lint lint_noreset_n8 8 $ROOT/rtl_var/noreset/pe_os.sv"
  echo "sim rtl_n8 pass N=8 RTL_DIR=$RTL"
  echo "sim rtl_noreset_n8 pass N=8 RTL_DIR=$RTL PE_OS=$ROOT/rtl_var/noreset/pe_os.sv"
  echo "sim rtl_n3 pass N=3 RTL_DIR=$RTL"
  echo "sim rtl_n2 pass N=2 RTL_DIR=$RTL"
  for m in $(python3 "$TB/mutants.py" --list); do echo "sim mut_$m caught N=8 A10_BLOCKS=20 RTL_DIR=$W/mut/$m"; done
} | xargs -P "$JOBS" -I{} bash -c '{}'

{ verilator --version; echo "cocotb $(cocotb-config --version)"; cat "$W"/res/*; } | tee "$LOGS/summary.txt"
! grep -q '^BAD' "$LOGS/summary.txt"
