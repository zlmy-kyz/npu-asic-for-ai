#!/usr/bin/env bash
# run.sh DIR [PROGRAMS] : step 2 of soc_v0, in WSL. All tests of the SoC while a second master
# uses the memory channel of the core (s2.patch, sim/stress.h). DIR: new folder, in the file
# system of WSL. PROGRAMS: random programs per seed, 300 if not given. Exit code 0: all passed
# and every situation that counts has been there.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); dir=${1:?usage: run.sh DIR [PROGRAMS]}; n=${2:-300}
export PATH=/opt/verilator-5.054/bin:/usr/bin:/bin
bash "$here/../../setup.sh" "$dir" "$here/s2.patch"; cd "$dir"
verilator --lint-only -Wall rtl/soc/mem_arb.sv > /dev/null && echo "lint of mem_arb: no warning"
python3 tools/build_sw.py > /dev/null
sim/build.sh 3 > build.log 2>&1 || { tail -20 build.log; exit 1; }
S=build/sim_w3/Vsoc; export S2_STAT=$PWD/stat.txt; : > "$S2_STAT"
printf 'hello echo\x04' > build/rx_echo.bin; printf 'TQ' > build/rx_sobel.bin
bad=0
part() {  # NAME SEED COMMAND...   one line, output kept in NAME_SEED.log
  local name=$1 seed=$2; shift 2
  if S2_SEED=$seed "$@" > "${name}_$seed.log" 2>&1; then echo "ok   $name, seed $seed: $(grep -aE '通过|一致，|PASS|CoreMark/MHz' "${name}_$seed.log" | tail -1 | tr -d '\r' | cut -c1-110)"
  else echo "BAD  $name, seed $seed"; tail -12 "${name}_$seed.log"; return 1; fi
}
# without the second master nothing may have changed, not even by a cycle
$S build/sw/coremark_sim.elf > coremark_off.log && grep -a 'CoreMark/MHz' coremark_off.log | tr -s ' ' | sed 's/^/second master off: /' & off=$!
pids=()
# one after the other: every run compiles to the same file names
for s in 1 2 3; do part riscv $s python3 scripts/riscv_tests.py --w 3 || bad=1; done
for s in 1 2 3; do part random $s python3 scripts/random_test.py -n "$n" --w 3 --seed $((s * 100000)) || bad=1; done
part ctest 1 python3 scripts/ctest.py --w 3 || bad=1
for s in 1 2; do
  for p in hello irq_test coremark_sim; do part $p $s $S build/sw/$p.elf & pids+=($!); done
  part echo $s $S build/sw/echo.elf --rx build/rx_echo.bin & pids+=($!)
  part sobel $s $S build/sw/sobel.elf --rx build/rx_sobel.bin & pids+=($!)
done
for p in "${pids[@]}"; do wait $p || bad=1; done
wait $off || bad=1
awk '{for (i = 1; i <= NF; i++) a[i] += $i} END {
  split("cycles|requests of the second master|  of these writes|read waits for a load|write waits for a load|read waits for the store buffer|write waits for the store buffer|load and store buffer at once|answer not taken at once|CPU uses a peripheral meanwhile|CPU is redirected meanwhile|trap or interrupt meanwhile|Sobel wants the channel, too|word changed while it was read", t, "|")
  for (i = 1; i <= 14; i++) { printf "%12d  %s\n", a[i], t[i]; if (!a[i]) zero = zero " [" t[i] "]" }
  printf "%12d  runs\n", NR; if (zero) { print "NEVER HAPPENED:" zero; exit 1 } }' "$S2_STAT" || bad=1
if [ $bad = 0 ]; then echo PASS; else echo FAILED; fi
exit $bad
