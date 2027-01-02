#!/usr/bin/env python3
"""long.py DIR PORT SECONDS : npu_long on the board (M8, M9 of soc_v1): images without a pause, every one
compared, and random accesses to a register of the NPU in between. DIR: folder made by setup.sh, with
tools/build_sw.py run and the bitstream loaded. Prints what the board says. Exit code 0: nothing wrong."""
import re, sys, time
from pathlib import Path
dir_ = Path(sys.argv[1]).resolve(); sys.path.insert(0, str(dir_ / "tools"))
import rvtool                                                   # noqa: E402
sec = int(sys.argv[3]); assert 0 < sec < 10000
board = rvtool.Board(sys.argv[2], 921600)
t = time.time()
out = board.run(str(dir_ / "build/sw/npu_long.bin"), timeout=40, send=b"%04d" % sec)
t = time.time() - t
m = re.search(r"npu_long: (\d+) s, (\d+) images, (\d+) wrong, (\d+) to (\d+) cycles; (\d+) x 128 accesses to a register, (\d+) wrong", out)
ok = bool(m) and re.search(r"^PASS", out, re.M) is not None and m[3] == m[7] == "0" and int(m[5]) <= 203000 and int(m[2]) > sec * 400
print("%s: %.0f s on the PC%s" % ("PASS" if ok else "FAILED", t, ", %.1f images per second" % (int(m[2]) / sec) if m else ", the program did not end"))
sys.exit(not ok)
