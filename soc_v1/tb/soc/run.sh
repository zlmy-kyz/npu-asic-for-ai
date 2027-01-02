#!/usr/bin/env bash
# run.sh DIR : step 4 of soc_v1, the whole SoC with two clocks, in WSL. DIR: new folder, in the file
# system of WSL. JOBS = simulations at a time (16). One line per test, output in DIR/log. Exit code 0:
# everything passed.
#   M5: every test of soc_v0/tb/soc/run.sh again, with the CPU at 155 and the NPU at 100 MHz. New:
#       no image takes more than 203,000 cycles of the NPU.
#   M6: 135/100, 160/100, 160/110 MHz, and two clocks of 100 MHz that slide past each other.
#   The software is the one of soc_v0. All with the synchroniser that is now and then late; the
#   board (S10_board) and the tests named real have the real one.
#   The CPU is compared with the reference model instruction by instruction, also while the NPU
#   writes the RAM. XSEED=n: all registers start with random values, and the clocks at another
#   moment. --reset-at: no comparison, the programs check themselves.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); v0=$here/../../../soc_v0; dir=${1:?usage: run.sh DIR}; J=${JOBS:-16}
export PATH=/opt/npu-venv/bin:/opt/verilator-5.054/bin:/usr/bin:/bin
unset CLK; bash "$here/../../setup.sh" "$dir"; python3 "$v0/sw/npu/make_data.py" "$dir/build/npu" 32
cd "$dir"; mkdir -p log; bad=0
( bash "$v0/setup.sh" plain && cd plain && python3 tools/build_sw.py ) > log/build_plain.log 2>&1 & plain=$!
python3 tools/build_sw.py > log/build_sw.log 2>&1 || { cat log/build_sw.log; exit 1; }
if grep -qE 'sw/npu.*warning' log/build_sw.log; then grep -m3 warning log/build_sw.log; bad=1; fi
sim/build_board.sh 3 > log/build_board.log 2>&1 & board=$!
( mkdir -p real && cp -r rtl sim model real/ && cd real && SYNC=real sim/build.sh 3 ) > log/build_real.log 2>&1 & real=$!
sim/build.sh 3 > log/build.log 2>&1 || { tail -5 log/build.log; exit 1; }
wait $real || { tail -5 log/build_real.log; exit 1; }
wait $board || { echo "BAD  sim/build_board.sh"; tail -3 log/build_board.log; exit 1; }
wait $plain || { tail -3 log/build_plain.log; exit 1; }
# the new files bring no warning; k_hz and k_div were there before
if grep -E '^%Warning.*rtl/(soc/(soc|npu_|mem_arb|cdc)|npu/)' log/build.log | grep -vE 'k_hz|k_div'; then echo "BAD  new warnings"; bad=1; else echo "ok   no new warning"; fi
# check_rtl.py takes local variables of functions in pp_lane.sv for signals used too early
if python3 scripts/check_rtl.py | grep -vE 'rtl/npu/pp_lane.sv:6[23]: [sc][23] |RTL 写法检查'; then echo "BAD  check_rtl"; bad=1; else echo "ok   check_rtl"; fi
printf 'hello echo\x04' > build/rx_echo.bin; printf 'TQ' > build/rx_sobel.bin
python3 -c "open('build/rx_irq.bin','wb').write(bytes((i*7+3)&255 for i in range(3000)))"
S=build/sim_w3/Vsoc
job() {  # NAME "WHAT MUST BE IN THE OUTPUT" COMMAND...      several: one per line; the last one is shown
  local name=$1 must=$2 x=ok m; shift 2
  "$@" > "log/$name.log" 2>&1 || x=BAD
  while IFS= read -r m; do [ -n "$m" ] && grep -qaE "$m" "log/$name.log" || x=BAD; done <<< "$must"
  # npu_mix: the reset has not reached the NPU
  if grep -qa 'in use before' "log/$name.log"; then x=BAD; fi
  printf '%-4s %-24s %s\n' $x "$name" "$(grep -aE "${must##*$'\n'}" "log/$name.log" | tail -1 | tr -d '\r' | cut -c1-130)"
  if [ $x = BAD ]; then grep -aE '周期|FAIL|WRONG|wrong|in use' "log/$name.log" | head -5; return 1; fi
}
# both sizes of npu_mix, and the limit of 32 requests must have come into play
MIX='requests in a row .* limit [1-9][0-9]* times'$'\n''^64 x 64: .* Sobel runs, 0 words different.* 0 images wrong'$'\n''^320 x 24: .* Sobel runs, 0 words different.* 0 images wrong'
IRQ='nobody 0, NPU 10, UART 10, both 10; served together 10'$'\n''^interrupts: '
BEHIND='^.npu behind it: [0-9]+ images, 0 wrong'
REBOOT='^irq_test: ok, its memory: ok'$'\n''^ended 25 times with the NPU at work'
start() { while [ "$(jobs -rp | wc -l)" -ge "$J" ]; do wait -n || bad=1; done; job "$@" & }
# the long ones first
start S1_random '300/300 通过' python3 scripts/random_test.py -n 300 --w 3 --seed 1
start S6_npu_test '^32 photos, 0 wrong' $S build/sw/npu_test.elf
# M6: layer by layer, images in a row, together with the Sobel, interrupts
k=0; SLIDE=10000000:10003000                                # 3 ps per cycle: every position once in 3,333 cycles
for c in 135_100=7407407:10000000 160_100=6250000:10000000 160_110=6250000:9090909 slide=$SLIDE; do
  n=${c%%=*}; c=${c#*=}; k=$((k + 1))
  start M6_${n}_test '^32 photos, 0 wrong' env CLK=$c XSEED=$((k + 100)) $S build/sw/npu_test.elf
  start M6_${n}_layers '^layer 11: 10 words, 0 bytes wrong' env CLK=$c XSEED=$((k + 110)) $S build/sw/npu_layers.elf
  start M6_${n}_mix "$MIX" env CLK=$c XSEED=$((k + 120)) $S build/sw/npu_mix.elf
  start M6_${n}_irq "$IRQ" env CLK=$c XSEED=$((k + 130)) $S build/sw/npu_irq.elf --rx build/rx_irq.bin
done
R=real/build/sim_w3/Vsoc
start real_npu_mix "$MIX" $R build/sw/npu_mix.elf
start real_npu_irq "$IRQ" $R build/sw/npu_irq.elf --rx build/rx_irq.bin
start S1_sobel '^PASS' $S build/sw/sobel.elf --rx build/rx_sobel.bin
start S10_board '^PASS' /usr/bin/python3 "$v0/tb/soc/board.py" .
start S7_coremark "$BEHIND" $S build/sw/coremark_sim_npu.elf
start S1_coremark '周期 1820227 ' $S build/sw/coremark_sim.elf              # not one cycle more than without the NPU
start S1_riscv '：93/93 通过' python3 scripts/riscv_tests.py --w 3
start S1_ctest '全部一致' python3 scripts/ctest.py --w 3
for p in hello irq_test; do start S1_$p '^PASS' $S build/sw/$p.elf; done
start S1_echo '^PASS' $S build/sw/echo.elf --rx build/rx_echo.bin
start S1_same_bytes '^the same bytes' bash "$v0/tb/soc/old.sh" . plain
start S4_npu_err '^PASS  ' $S build/sw/npu_err.elf
start S4_npu_api '^PASS  ' $S build/sw/npu_api.elf
start S6_npu_demo '^demo: 3 pictures, all right' python3 "$v0/tb/soc/demo.py" $S build/sw/npu_demo.elf build/npu
start S7_ctest "$BEHIND" $S build/sw/ctest_npu.elf
start S7_hello "$BEHIND" $S build/sw/hello_npu.elf
start S8_npu_mix "$MIX" $S build/sw/npu_mix.elf
start S9_npu_irq "$IRQ" $S build/sw/npu_irq.elf --rx build/rx_irq.bin
start S10_npu_reboot "$REBOOT" $S build/sw/npu_reboot.elf
# again with random start values
for i in 1 2; do
  start S6_npu_test_start$i '^32 photos, 0 wrong' env XSEED=$((i + 40)) $S build/sw/npu_test.elf
  start S6_npu_demo_start$i '^demo: 3 pictures, all right' env XSEED=$((i + 40)) python3 "$v0/tb/soc/demo.py" $S build/sw/npu_demo.elf build/npu
  start S7_coremark_start$i "$BEHIND" env XSEED=$((i + 50)) $S build/sw/coremark_sim_npu.elf
done
for i in 1 2 3; do
  start S4_npu_err_start$i '^PASS  ' env XSEED=$((i + 30)) $S build/sw/npu_err.elf
  start S4_npu_api_start$i '^PASS  ' env XSEED=$((i + 30)) $S build/sw/npu_api.elf
  start S7_ctest_start$i "$BEHIND" env XSEED=$((i + 50)) $S build/sw/ctest_npu.elf
  start S7_hello_start$i "$BEHIND" env XSEED=$((i + 50)) $S build/sw/hello_npu.elf
  start S10_npu_reboot_start$i "$REBOOT" env XSEED=$((i + 60)) $S build/sw/npu_reboot.elf
done
for i in 1 2 3 4 5; do
  start S5_layers_start$i '^layer 11: 10 words, 0 bytes wrong' env XSEED=$i $S build/sw/npu_layers.elf
  start S8_npu_mix_start$i "$MIX" env XSEED=$((i + 10)) $S build/sw/npu_mix.elf
  start S9_npu_irq_start$i "$IRQ" env XSEED=$((i + 20)) $S build/sw/npu_irq.elf --rx build/rx_irq.bin
done
for i in $(seq 1 16); do
  at=$((9000 + i * i * 3779)); start S10_reset_$at "$MIX" $S build/sw/npu_mix.elf --nocheck --reset-at $at
done
# the same with random start values, and later: in the second half the lines are 320 pixels long
for i in $(seq 1 8); do
  at=$((790000 + i * 133003)); start S10_reset_${at}_start$i "$MIX" env XSEED=$((i + 70)) $S build/sw/npu_mix.elf --nocheck --reset-at $at
done
while [ "$(jobs -rp | wc -l)" -gt 0 ]; do wait -n || bad=1; done
# one image: at most 203,000 cycles of the NPU, at every frequency
most=$(grep -ahoE '[0-9]+ to [0-9]+ cycles' log/*npu_test*.log log/M6_*_test.log | awk '$3 > m {m = $3} END {print m + 0}')
if [ "$most" -gt 0 ] && [ "$most" -le 203000 ]; then echo "ok   an image takes at most $most cycles of the NPU"; else echo "BAD  an image takes $most cycles of the NPU"; bad=1; fi
# what the programs print with the NPU behind them must be what they print without
same() { if [ -s "$1" ] && cmp -s "$1" "$2"; then echo "ok   $3"; else echo "BAD  $3"; diff "$1" "$2" | head -5; bad=1; fi; }
crc() { grep -a 'crc' "$1" | tr -d '\r'; }
crc log/S1_coremark.log > log/a; crc log/S7_coremark.log > log/b; same log/a log/b "S7 CoreMark: the same checksums"
gcc -O1 -fwrapv -w -DHOST sw/ctest/main.c -o build/ctest_host; build/ctest_host > log/a; tr -d '\r' < log/S7_ctest.log | head -c "$(stat -c %s log/a)" > log/b; same log/a log/b "S7 C test: the same output as on the PC"
grep -ahE 'photos, 0 wrong|CPU at the same time' log/S6_npu_test.log | tr -d '\r'; grep -ahE 'Sobel runs|in a row' log/S8_npu_mix.log | tr -d '\r'; grep -ahE '^(interrupt|images|both pending)' log/S9_npu_irq.log | tr -d '\r'
for f in S1 S7; do echo "CoreMark/MHz, $f: $(grep -a 'CoreMark/MHz' log/${f}_coremark.log | tr -dc '0-9.')"; done
if [ $bad = 0 ]; then echo PASS; else echo FAILED; fi
exit $bad
