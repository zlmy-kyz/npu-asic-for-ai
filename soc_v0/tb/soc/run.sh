#!/usr/bin/env bash
# run.sh DIR : step 4 of soc_v0, the whole SoC with the NPU, in WSL. DIR: new folder, in the
# file system of WSL. S1, S4 .. S10 of the spec (S2: tb/s2, S3: tb/mem). JOBS = simulations at
# a time (12). One line per test, output in DIR/log. Exit code 0: everything passed.
#   The CPU is compared with the reference model instruction by instruction, also while the NPU
#   writes the RAM. XSEED=n: all registers start with random values. --reset-at: no comparison,
#   the programs check themselves.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); dir=${1:?usage: run.sh DIR}; J=${JOBS:-12}
export PATH=/opt/npu-venv/bin:/opt/verilator-5.054/bin:/usr/bin:/bin
bash "$here/../../setup.sh" "$dir" npu; python3 "$here/../../sw/npu/make_data.py" "$dir/build/npu" 32
cd "$dir"; mkdir -p log; bad=0
python3 tools/build_sw.py > log/build_sw.log 2>&1 || { cat log/build_sw.log; exit 1; }
if grep -qE 'sw/npu.*warning' log/build_sw.log; then grep -m3 warning log/build_sw.log; bad=1; fi
sim/build.sh 3 > log/build.log 2>&1 || { tail -5 log/build.log; exit 1; }
# the new files bring no warning; k_hz and k_div were there before
if grep -E '^%Warning.*rtl/(soc/(soc|npu_mem|mem_arb)|npu/)' log/build.log | grep -vE 'k_hz|k_div'; then echo "BAD  new warnings"; bad=1; else echo "ok   no new warning"; fi
# check_rtl.py takes local variables of functions in pp_lane.sv for signals used too early
if python3 scripts/check_rtl.py | grep -vE 'rtl/npu/pp_lane.sv:6[23]: [sc][23] |RTL 写法检查'; then echo "BAD  check_rtl"; bad=1; else echo "ok   check_rtl"; fi
printf 'hello echo\x04' > build/rx_echo.bin; printf 'TQ' > build/rx_sobel.bin
python3 -c "open('build/rx_irq.bin','wb').write(bytes((i*7+3)&255 for i in range(3000)))"
S=build/sim_w3/Vsoc
job() {  # NAME "WHAT MUST BE IN THE OUTPUT" COMMAND...      last line that matters is shown
  local name=$1 must=$2 x; shift 2
  # "in use before": npu_mix, the reset has not reached the NPU
  if "$@" > "log/$name.log" 2>&1 && grep -qaE "$must" "log/$name.log" && ! grep -qa 'in use before' "log/$name.log"; then x=ok; else x=BAD; fi
  printf '%-4s %-24s %s\n' $x "$name" "$(grep -aE "$must" "log/$name.log" | tail -1 | tr -d '\r' | cut -c1-120)"
  if [ $x = BAD ]; then grep -aE '周期|FAIL|WRONG|wrong|in use' "log/$name.log" | head -5; return 1; fi
}
pids=(); start() { while [ "$(jobs -rp | wc -l)" -ge "$J" ]; do wait -n || bad=1; done; job "$@" & }
# the long ones first
start S1_random '300/300 通过' python3 scripts/random_test.py -n 300 --w 3 --seed 1
start S6_npu_test '^32 photos, 0 wrong' $S build/sw/npu_test.elf
start S1_sobel '^PASS' $S build/sw/sobel.elf --rx build/rx_sobel.bin
start S7_coremark '^.npu behind it: [0-9]+ images, 0 wrong' $S build/sw/coremark_sim_npu.elf
start S1_coremark '周期 1820227 ' $S build/sw/coremark_sim.elf              # not one cycle more than without the NPU
start S1_riscv '：93/93 通过' python3 scripts/riscv_tests.py --w 3
start S1_ctest '全部一致' python3 scripts/ctest.py --w 3
for p in hello irq_test; do start S1_$p '^PASS' $S build/sw/$p.elf; done
start S1_echo '^PASS' $S build/sw/echo.elf --rx build/rx_echo.bin
start S4_npu_err '^PASS  ' $S build/sw/npu_err.elf
start S7_ctest '^.npu behind it: [0-9]+ images, 0 wrong' $S build/sw/ctest_npu.elf
start S7_hello '^.npu behind it: [0-9]+ images, 0 wrong' $S build/sw/hello_npu.elf
start S8_npu_mix 'Sobel runs, 0 words different.* 0 images wrong' $S build/sw/npu_mix.elf
start S9_npu_irq '^interrupts: ' $S build/sw/npu_irq.elf --rx build/rx_irq.bin
for i in 1 2 3 4 5; do
  start S5_layers_start$i '^layer 11: 10 words, 0 bytes wrong' env XSEED=$i $S build/sw/npu_layers.elf
  start S8_npu_mix_start$i 'Sobel runs, 0 words different.* 0 images wrong' env XSEED=$((i + 10)) $S build/sw/npu_mix.elf
  start S9_npu_irq_start$i '^interrupts: ' env XSEED=$((i + 20)) $S build/sw/npu_irq.elf --rx build/rx_irq.bin
done
for i in $(seq 1 16); do
  at=$((9000 + i * i * 3779)); start S10_reset_$at 'Sobel runs, 0 words different.* 0 images wrong' $S build/sw/npu_mix.elf --nocheck --reset-at $at
done
while [ "$(jobs -rp | wc -l)" -gt 0 ]; do wait -n || bad=1; done
# what the programs print with the NPU behind them must be what they print without
same() { if [ -s "$1" ] && cmp -s "$1" "$2"; then echo "ok   $3"; else echo "BAD  $3"; diff "$1" "$2" | head -5; bad=1; fi; }
crc() { grep -a 'crc' "$1" | tr -d '\r'; }
crc log/S1_coremark.log > log/a; crc log/S7_coremark.log > log/b; same log/a log/b "S7 CoreMark: the same checksums"
gcc -O1 -fwrapv -w -DHOST sw/ctest/main.c -o build/ctest_host; build/ctest_host > log/a; tr -d '\r' < log/S7_ctest.log | head -c "$(stat -c %s log/a)" > log/b; same log/a log/b "S7 C test: the same output as on the PC"
grep -ahE 'photos, 0 wrong|CPU at the same time' log/S6_npu_test.log | tr -d '\r'; grep -ah 'Sobel runs' log/S8_npu_mix.log | tr -d '\r'; grep -ahE '^(interrupt|images)' log/S9_npu_irq.log | tr -d '\r'
for f in S1 S7; do echo "CoreMark/MHz, $f: $(grep -a 'CoreMark/MHz' log/${f}_coremark.log | tr -dc '0-9.')"; done
if [ $bad = 0 ]; then echo PASS; else echo FAILED; fi
exit $bad
