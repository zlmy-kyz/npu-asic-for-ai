#!/usr/bin/env bash
# old.sh DIR PLAIN : are the programs of the SoC that do not use the NPU the same, byte by byte, as
# in the SoC without it? PLAIN: folder made by setup.sh without npu. Both with tools/build_sw.py run.
bad=0
for p in hello irq_test echo sobel ctest coremark_sim coremark bootloader; do
  if [ -s "$2/build/sw/$p.bin" ] && cmp -s "$1/build/sw/$p.bin" "$2/build/sw/$p.bin"; then same="${same:-} $p"; else echo "$p: DIFFERENT"; bad=1; fi
done
[ $bad = 1 ] || echo "the same bytes as without the NPU:$same"
exit $bad
