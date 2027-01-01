#!/usr/bin/env bash
# run.sh OUT [BURSTS] : step 3 of soc_v0, npu_mem alone, in WSL. OUT: new folder, in the file
# system of WSL. BURSTS per seed, 400000 if not given. RTL = other folder with npu_mem.sv and
# mem_arb.sv (mutants.py uses it), SEEDS = seeds. Exit code 0: lint clean and all seeds pass.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); out=${1:?usage: run.sh OUT [BURSTS]}; n=${2:-400000}
rtl=${RTL:-$here/../../rtl}; export PATH=/opt/verilator-5.054/bin:/usr/bin:/bin
[ ! -e "$out" ] || { echo "$out is already there"; exit 1; }
mkdir -p "$out"
slice=${RSLICE:-}
if [ -z "$slice" ]; then bash "$here/../../setup.sh" "$out/soc"; slice=$out/soc/rtl/core/rslice.sv; fi
if [ -z "${NOLINT:-}" ]; then
  if verilator --lint-only -Wall --top-module npu_mem "$rtl/npu_mem.sv" "$rtl/mem_arb.sv" > "$out/lint.log" 2>&1 && ! grep -q '%Warning' "$out/lint.log"
  then echo "ok   lint, no warning"; else cat "$out/lint.log"; echo FAILED; exit 1; fi
fi
verilator --binary -O3 -j 4 --assert --x-initial unique --x-assign unique -Wno-fatal --top-module tb_mem --Mdir "$out/obj" \
  "$here/tb_mem.sv" "$rtl/npu_mem.sv" "$rtl/mem_arb.sv" "$slice" > "$out/build.log" 2>&1 || { grep -m5 Error "$out/build.log"; echo "FAILED to build"; exit 2; }
pids=(); bad=0
for s in ${SEEDS:-1 2 3 4 5 6 7 8}; do
  ( timeout 300 "$out/obj/Vtb_mem" "+n=$n" +verilator+rand+reset+2 "+verilator+seed+$s" 2>&1 | grep -v '^- ' > "$out/seed$s.log" || true
    if grep -q '^PASS' "$out/seed$s.log"; then echo "ok   seed $s: $(head -1 "$out/seed$s.log")"; echo "     $(sed -n 2p "$out/seed$s.log")"; else echo "BAD  seed $s"; head -4 "$out/seed$s.log"; exit 1; fi ) & pids+=($!)
done
for p in "${pids[@]}"; do wait "$p" || bad=1; done
if [ $bad = 0 ]; then echo PASS; else echo FAILED; fi
exit $bad
