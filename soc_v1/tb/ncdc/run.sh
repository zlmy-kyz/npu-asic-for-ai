#!/usr/bin/env bash
# run.sh OUT [BURSTS] : M2, M3 and M4 of soc_v1, in WSL. OUT: new folder, in the file system of WSL.
# BURSTS per seed, 200000 if not given: with 16 seeds the 3.2 million of the spec. RTL = other folder
# with soc_v1/rtl (mutants.py uses it), SEEDS = seeds, SOC = a folder made by soc_v0/setup.sh. One more run uses the real cdc_sync.
# Exit code 0: lint clean, 3 stages everywhere, all seeds pass.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); root=$here/../../..; out=${1:?usage: run.sh OUT [BURSTS]}; n=${2:-200000}
rtl=${RTL:-$here/../../rtl}; export PATH=/opt/verilator-5.054/bin:/usr/bin:/bin
[ ! -e "$out" ] || { echo "$out is already there"; exit 1; }
mkdir -p "$out"
soc=${SOC:-}; if [ -z "$soc" ]; then bash "$root/soc_v0/setup.sh" "$out/soc"; soc=$out/soc; fi
cdc="$rtl/npu_cdc.sv $rtl/cdc_hand.sv $rtl/cdc_fifo.sv $rtl/cdc_rst.sv"
if [ -z "${NOLINT:-}" ]; then
  if verilator --lint-only -Wall --top-module npu_cdc $cdc "$rtl/cdc_sync.sv" > "$out/lint.log" 2>&1 && ! grep -q '%Warning' "$out/lint.log"
  then echo "ok   lint npu_cdc, no warning"; else cat "$out/lint.log"; echo FAILED; exit 1; fi
  python3 "$here/../cdc/check_stages.py" "$rtl" || { echo FAILED; exit 1; }
fi
build() {  # NAME SYNC
  verilator --binary --timing -O3 -j 4 --assert --x-initial unique --x-assign unique -Wno-fatal --timescale 1ps/1ps --top-module tb_ncdc --Mdir "$out/$1" \
    $2 "$here/tb_ncdc.sv" $cdc "$root/soc_v0/rtl/npu_mem.sv" "$root/soc_v0/rtl/mem_arb.sv" "$root/npu_v0/rtl/npu_regs.sv" \
    "$soc/rtl/core/rslice.sv" "$soc/rtl/soc/apb_bridge.sv" > "$out/$1.log" 2>&1 || { grep -m5 Error "$out/$1.log"; echo "FAILED to build"; exit 2; }
}
sed '/^module cdc_sync/,$d' "$here/../cdc/cdc_sync_rand.sv" > "$out/pkg.sv"      # the real synchroniser needs the package
build rand "$here/../cdc/cdc_sync_rand.sv" & p1=$!
build real "$out/pkg.sv $rtl/cdc_sync.sv" & p2=$!
wait $p1; wait $p2
pids=(); bad=0
one() {  # BUILD SEED
  timeout 900 "$out/$1/Vtb_ncdc" "+n=$n" +verilator+rand+reset+2 "+verilator+seed+$2" 2>&1 | grep -v '^- ' > "$out/$1$2.log" || true
  if grep -q '^PASS' "$out/$1$2.log"; then printf '%s\n' "$(sed -n "1s/^PASS /ok   $1, seed $2: /p;2,3s/^/     /p" "$out/$1$2.log")"; else echo "BAD  $1, seed $2: $(head -1 "$out/$1$2.log")"; return 1; fi
}
for s in ${SEEDS:-$(seq 1 16)}; do one rand $s & pids+=($!); done
one real 1 & pids+=($!)
for p in "${pids[@]}"; do wait "$p" || bad=1; done
if [ $bad = 0 ]; then echo PASS; else echo FAILED; fi
exit $bad
