#!/usr/bin/env python3
"""board.py DIR [NAME ...] : the whole board in the simulation: fpga_top with the real boot program,
which loads one program after the other through the serial port, without a reset, as on the
PYNQ-Z2. DIR: folder made by setup.sh DIR npu, with sim/build_board.sh and tools/build_sw.py run.
tools/npu_board.py does the tests, the same as on the board; NAME: which, by default two that end
with the interrupt of the NPU on, and after each an old program. Needs pyserial. Exit code 0: passed."""
import os
import subprocess
import sys
from pathlib import Path

dir_, names = Path(sys.argv[1]).resolve(), sys.argv[2:] or ["hello", "leave_trap", "irq_test", "leave_return", "irq_test"]
board = subprocess.Popen([str(dir_ / "build/board/run.sh")], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
try:
    port = board.stdout.readline().strip()                      # the first line is the name of the serial port
    print("simulated board at " + port, flush=True)
    # the rate means nothing here; a low one makes the PC wait longer for the loading. SILENT: seconds
    # without a character until a program counts as stuck
    r = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[2] / "tools/npu_board.py"), str(dir_), port, "test"] + names,
                       env=dict(os.environ, BAUD="9600", SILENT="20"), timeout=float(os.environ.get("LIMIT", 300)))
finally:
    board.kill()
sys.exit(r.returncode)
