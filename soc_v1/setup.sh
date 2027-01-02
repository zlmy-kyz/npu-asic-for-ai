#!/usr/bin/env bash
# setup.sh DIR : puts the SoC with two clocks together in the new folder DIR: soc_v0/setup.sh DIR npu,
# soc_v1/rtl over DIR/rtl/soc, soc_v1/sim and the random synchroniser into DIR/sim, soc.patch on top
# (fpga_top.sv, the test bench, the stand-ins for the clock blocks). The software stays the same,
# soc_v1/sw adds npu_long, a test for the board, and corrects the test npu_irq.
# SOC_REPO: see soc_v0/setup.sh. Works in Git Bash and in WSL.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); dir=${1:?usage: setup.sh DIR}
bash "$here/../soc_v0/setup.sh" "$dir" npu > /dev/null
cp "$here"/rtl/*.sv "$dir/rtl/soc/"; cp "$here"/sim/* "$here/tb/cdc/cdc_sync_rand.sv" "$dir/sim/"
cp -r "$here/sw/." "$dir/sw/"
patch -s -p1 -d "$dir" < "$here/soc.patch"
echo "SoC with two clocks in $dir"
