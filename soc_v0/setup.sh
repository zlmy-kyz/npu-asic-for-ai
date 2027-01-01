#!/usr/bin/env bash
# setup.sh DIR [npu | PATCH ...] : puts the whole SoC together in the new folder DIR.
#   - the SoC of github.com/zlmy-kyz/advanced-projects at one fixed commit, never changed there
#   - npu: soc_v0/rtl/*.sv over DIR/rtl/soc, the RTL of the NPU in DIR/rtl/npu, soc_v0/sw and
#     soc_v0/sim over DIR/sw and DIR/sim, npu.patch on top
#   - patches: npu_mem.sv and mem_arb.sv in DIR/rtl/soc, the patches on top
# SOC_REPO = a local clone; by default the one of this PC, otherwise it is fetched from GitHub.
# Works in Git Bash and in WSL.
set -euo pipefail
COMMIT=fd3f821
here=$(cd "$(dirname "$0")" && pwd); dir=${1:?usage: setup.sh DIR [npu | PATCH ...]}; shift
npu=; if [ "${1:-}" = npu ]; then npu=1; shift; fi
patches=(); for p in "$@"; do patches+=("$(cd "$(dirname "$p")" && pwd)/$(basename "$p")"); done
[ ! -e "$dir" ] || { echo "$dir is already there, nothing done"; exit 1; }
repo=${SOC_REPO:-}
if [ -z "$repo" ]; then
  for r in /d/advanced-project/advanced-projects /mnt/d/advanced-project/advanced-projects; do
    if [ -d "$r/.git" ]; then repo=$r; break; fi
  done
fi
mkdir -p "$dir"; dir=$(cd "$dir" && pwd)
if [ -z "$repo" ]; then
  git clone -q https://github.com/zlmy-kyz/advanced-projects "$dir/.soc"; repo=$dir/.soc
fi
# the files as they are in the commit: LF, without local changes. The repository may belong to
# the Windows user while this runs in WSL, hence safe.directory.
git -c safe.directory='*' -c core.autocrlf=false -C "$repo" archive $COMMIT | tar -x -C "$dir"
rm -rf "$dir/.soc"
if [ -n "$npu" ]; then
  root=$here/..; mkdir "$dir/rtl/npu"
  cp "$here"/rtl/*.sv "$dir/rtl/soc/"
  # the SRAMs as block RAM: the FPGA version of sram_1024x64.sv, not the one with the IHP macro
  cp "$root"/npu_v0/rtl/*.sv "$root/buffer_v0/rtl/npu_buf.sv" "$root/npu_v0/rtl_var/fpga/sram_1024x64.sv" "$root"/array_v0/rtl/*.sv "$dir/rtl/npu/"
  cp -r "$here/sw/." "$dir/sw/"; cp "$here"/sim/* "$dir/sim/"
  patches+=("$here/npu.patch")
elif [ ${#patches[@]} -gt 0 ]; then
  cp "$here/rtl/npu_mem.sv" "$here/rtl/mem_arb.sv" "$dir/rtl/soc/"
fi
if [ ${#patches[@]} -gt 0 ]; then
  for p in "${patches[@]}"; do patch -s -p1 -d "$dir" < "$p"; done
fi
echo "SoC $COMMIT in $dir${patches[*]:+, with ${patches[*]##*/}}"
