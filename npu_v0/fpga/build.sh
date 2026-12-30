#!/usr/bin/env bash
# build.sh OUTDIR [bit] : runs build.tcl, in Git Bash on Windows. If Vivado fails in the
# block design (see build.tcl) it is started again, at most 8 times; any other failure
# ends it. Needs VIVADO=path of vivado.bat, or the default below.
set -u
here=$(cd "$(dirname "$0")" && pwd); out=$1; mode=${2:-}
VIVADO=${VIVADO:-/d/Xilinx/Vivado/2019.2/bin/vivado.bat}
mkdir -p "$out"
for try in 1 2 3 4 5 6 7 8; do
  "$VIVADO" -mode batch -source "$(cygpath -m "$here/build.tcl")" -nojournal -nolog -tclargs "$(cygpath -m "$out")/p" $mode > "$out/try$try.txt" 2>&1
  if grep -q '^DONE' "$out/try$try.txt"; then echo "try $try: $(grep '^DONE' "$out/try$try.txt")"; exit 0; fi
  if grep -q '^BLOCK DESIGN COMPLETE' "$out/try$try.txt"; then echo "try $try: failed after the block design"; grep -E '^(ERROR|FAILED)' "$out/try$try.txt" | head -5; exit 1; fi
  echo "try $try: $(grep -m1 "couldn't read\|^ERROR" "$out/try$try.txt" | cut -c1-150)"
done
exit 1
