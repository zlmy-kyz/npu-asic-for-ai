#!/usr/bin/env python3
"""demo.py SIM ELF DATA [OPTIONS OF SIM] : npu_demo in the simulation. Three pictures go in through
the serial port; scores and class must be the ones of the reference (DATA: folder of make_data.py).
The PC waits for an answer before it sends the next picture, sim/tb.cpp does not: so zeros, which
npu_demo skips, fill the time in which the NPU works. Exit code 0: all right."""
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sim, elf, data, options = sys.argv[1], sys.argv[2], Path(sys.argv[3]), sys.argv[4:]
N = 3
photos, right = (data / "photos.bin").read_bytes(), (data / "results.bin").read_bytes()
with tempfile.TemporaryDirectory() as t:
    rx = os.path.join(t, "rx")
    Path(rx).write_bytes(b"".join(b"I" + photos[3072 * i:3072 * (i + 1)] + bytes(2000) for i in range(N)) + b"Q")
    r = subprocess.run([sim, elf, "--rx", rx] + options, capture_output=True)
head, _, out = r.stdout.partition(b"NPU READY\r\n")
bad = r.returncode != 0 or not out
for i in range(N):
    a, want = out[17 * i:17 * (i + 1)], list(struct.unpack_from("<10b", right, 10 * i))
    if len(a) < 17 or a[:1] != b"K":
        print("picture %d: WRONG, no answer" % i)
        bad = True
        break
    *scores, best, cycles = struct.unpack("<10bBxi", a[1:])
    ok = scores == want and best == want.index(max(want)) and cycles > 0
    bad |= not ok
    print("picture %d: class %d, %d cycles, %s" % (i, best, cycles, "the same as the reference" if ok else "WRONG, %s must be %s" % (scores, want)))
print((r.stdout + r.stderr)[-300:].decode(errors="replace").strip().splitlines()[-2:][0] if r.stdout else r.stderr.decode(errors="replace"))
print("FAILED" if bad else "demo: %d pictures, all right" % N)
sys.exit(bad)
