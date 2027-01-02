#!/usr/bin/env bash
# run.sh OUT [WORDS] : M1 of soc_v1, in WSL. OUT: new folder, in the file system of WSL. WORDS per
# seed, 400000 if not given. RTL = other folder with the three modules (mutants.py uses it), SEEDS =
# seeds with the random synchroniser. One more run uses the real cdc_sync.
# Exit code 0: lint clean, 3 stages everywhere, all seeds pass.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); out=${1:?usage: run.sh OUT [WORDS]}; n=${2:-400000}
rtl=${RTL:-$here/../../rtl}; export PATH=/opt/verilator-5.054/bin:/usr/bin:/bin
[ ! -e "$out" ] || { echo "$out is already there"; exit 1; }
mkdir -p "$out"
if [ -z "${NOLINT:-}" ]; then
  for m in cdc_sync cdc_hand cdc_fifo; do
    f="$rtl/$m.sv"; [ $m = cdc_sync ] || f="$f $rtl/cdc_sync.sv"
    if verilator --lint-only -Wall --top-module $m $f > "$out/lint_$m.log" 2>&1 && ! grep -q '%Warning' "$out/lint_$m.log"
    then echo "ok   lint $m, no warning"; else cat "$out/lint_$m.log"; echo FAILED; exit 1; fi
  done
  python3 "$here/check_stages.py" "$rtl" || { echo FAILED; exit 1; }
fi
build() {  # NAME SYNC
  verilator --binary --timing -O3 -j 4 --assert --x-initial unique --x-assign unique -Wno-fatal --timescale 1ps/1ps --top-module tb_cdc --Mdir "$out/$1" \
    $2 "$here/tb_cdc.sv" "$rtl/cdc_hand.sv" "$rtl/cdc_fifo.sv" > "$out/$1.log" 2>&1 || { grep -m5 Error "$out/$1.log"; echo "FAILED to build"; exit 2; }
}
# the real synchroniser needs the package of the other one, without its module
sed '/^module cdc_sync/,$d' "$here/cdc_sync_rand.sv" > "$out/pkg.sv"
build rand "$here/cdc_sync_rand.sv" & p1=$!
build real "$out/pkg.sv $rtl/cdc_sync.sv" & p2=$!
wait $p1; wait $p2
pids=(); bad=0
one() {  # BUILD SEED
  timeout 600 "$out/$1/Vtb_cdc" "+n=$n" +verilator+rand+reset+2 "+verilator+seed+$2" 2>&1 | grep -v '^- ' > "$out/$1$2.log" || true
  if grep -q '^PASS' "$out/$1$2.log"; then echo "ok   $1, seed $2: $(sed -n 's/^PASS //p' "$out/$1$2.log")"; else echo "BAD  $1, seed $2: $(head -2 "$out/$1$2.log" | tr '\n' ' ')"; return 1; fi
}
for s in ${SEEDS:-1 2 3 4 5 6 7 8}; do one rand $s & pids+=($!); done
one real 1 & pids+=($!)
for p in "${pids[@]}"; do wait "$p" || bad=1; done
if [ $bad = 0 ]; then echo PASS; else echo FAILED; fi
exit $bad
