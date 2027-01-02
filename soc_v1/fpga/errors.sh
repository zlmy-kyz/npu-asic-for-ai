#!/usr/bin/env bash
# errors.sh OUT SYN : the errors 16 to 18 of the spec, which only Vivado can notice: does ck_cross (check.tcl)
# see them? In Git Bash. OUT: new folder; SYN: folder made by setup.sh in which impl.tcl synth has passed.
#   16  the interrupt does not go through a synchroniser
#   17  one more line goes across, past npu_cdc
#   18  one constraint is missing
# 16 and 17 are synthesised, 2 at a time, about 6 minutes; if OUT is there already, its netlists are used
# again. Exit code 0: all noticed for the right reason.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd); out=${1:?usage: errors.sh OUT SYN}; syn=$(cd "${2:?}" && pwd); V=${VIVADO:-/d/Xilinx/Vivado/2019.2/bin/vivado.bat}
new=1; [ -e "$out" ] && new=; mkdir -p "$out"; out=$(cd "$out" && pwd)
run() {  # NAME MODE
  ( cd "$out/$1" && "$V" -mode batch -nojournal -log v.log -source "$(cygpath -m "$here/impl.tcl")" -tclargs "$2" > /dev/null 2>&1; grep -E "^(M7|IMPL|ERROR)" v.log > "$out/$1.txt" )
}
change() {  # FILE OLD NEW : exactly once
  python - "$@" <<'PY'
import sys
p, a, b = sys.argv[1:]; s = open(p, encoding='utf-8', newline='').read()
assert s.count(a) == 1, (p, s.count(a), a); open(p, 'w', encoding='utf-8', newline='').write(s.replace(a, b))
PY
}
if [ -n "$new" ]; then
for n in 16 17; do bash "$here/../setup.sh" "$out/$n" > /dev/null || exit 1; done
change "$out/16/rtl/soc/npu_cdc.sv" "cdc_sync u_irq (.clk(clk_cpu), .rst_n(c_rst_n), .d(n_irq), .q(irq));" "assign irq = n_irq;" || exit 1
change "$out/17/rtl/soc/soc.sv" "assign meip = uart_irq || npu_irq;" "assign meip = uart_irq || npu_irq || n_werr;" || exit 1
mkdir -p "$out/18/build/vivado/w3_div50"; cp -r "$syn/fpga" "$out/18/"; cp "$syn/build/vivado/w3_div50/synth.dcp" "$out/18/build/vivado/w3_div50/"
change "$out/18/fpga/pynq_z2.xdc" "set_max_delay -datapath_only -from [get_cells u_soc/u_npu/u_regs/irq_reg] -to [get_cells {u_soc/u_cdc/u_irq/s_reg[0]*}] 6.45" "" || exit 1
run 16 synth & run 17 synth & wait
fi
for n in 16 17 18; do run $n cross; done
bad=0
must() {  # NAME TEXT...
  local n=$1 x; shift
  for x in "$@"; do if grep -qE "$x" "$out/$n.txt"; then echo "ok     $n: $(grep -E "$x" "$out/$n.txt" | head -1 | cut -c1-200)"; else echo "MISSED $n: no line with '$x'"; bad=1; fi; done
}
must 16 'not in the table: u_soc/u_npu/u_regs/irq_reg' 'BAD paths between the clocks' 'BAD interrupt +0 endpoints' 'BAD report_cdc: [1-9][0-9]* critical'
must 17 'not in the table: u_soc/u_cdc/u_done/d_' 'BAD paths between the clocks' 'BAD report_cdc: [1-9][0-9]* critical'
must 18 "held to '' .* u_soc/u_npu/u_regs/irq_reg" 'BAD each with its set_max_delay' 'BAD interrupt .* slack -'
[ $bad = 0 ] && echo "all noticed" || echo FAILED
exit $bad
