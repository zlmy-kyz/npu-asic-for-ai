"""On the board, over JTAG (pynq.py in this folder): every layer of some images against the
reference, and three things that must be noticed. The same checks as tb/test_board.py.
    python check_layers.py FOLDER [IMAGE ...]         FOLDER = output of pack.py
"""
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(sys.argv[1]).resolve())]
import numpy as np                                              # noqa: E402

from npu import IRQ, Npu, NpuError                              # noqa: E402
from pynq import MMIO                                           # noqa: E402

folder = Path(sys.argv[1])
npu = Npu(folder)
images = np.fromfile(folder / "images.bin", np.uint8).reshape(-1, 3, 32, 32) ^ 0x80
want = np.array([i["result"] for i in npu.info["images"]], np.int8)
expect, size, ok = (folder / "expect.bin").read_bytes(), npu.info["expect_bytes"], True


def check(what, good, shown):
    global ok
    ok &= bool(good)
    print("%-4s %s: %s" % ("ok" if good else "BAD", what, shown), flush=True)


def name(r):
    return "all layers right" if r is None else "first wrong layer %d, %d bytes" % (r[0]["n"], r[1])


for i in [int(x) for x in sys.argv[2:]] or [0, 4]:
    r = npu.wrong_layer(images[i], expect[i * size:(i + 1) * size])
    check("image %d, layer by layer" % i, r is None, name(r))

r = npu.wrong_layer(images[4], expect[5 * size:6 * size])
check("compared with another image, must name layer 1", r and r[0]["n"] == 1, name(r))

# one word of the weights of layer 9 changed in the memory
words, at, starts = np.asarray(npu.weights), 0, []
while at < len(words):
    starts.append(at)
    at += (int(words[at]) & 0x7FF) + 1
at = starts[npu.info["layers"][8]["first_slice"]] + 6
npu.weights[at] ^= np.uint64(0x4040404040404040)
npu.weights.sync_to_device()
r = npu.wrong_layer(images[4], expect[4 * size:5 * size])
check("weight changed, must name layer 9", r and r[0]["n"] == 9, name(r))
got, _ = npu.run(images[:4])
n = int((got != want[:4]).any(axis=1).sum())
check("weight changed, run() must give wrong results", n > 0, "%d of 4 images wrong" % n)
npu.weights[at] ^= np.uint64(0x4040404040404040)

# broken header of the first slice, then repaired
npu.weights[0] ^= np.uint64(1 << 60)
npu.weights.sync_to_device()
try:
    npu.run(images[:1])
    check("broken header, must stop", False, "no error")
except NpuError as e:
    check("broken header, must stop", "header" in str(e), e)
npu.weights[0] ^= np.uint64(1 << 60)
npu.weights.sync_to_device()
got, cycles = npu.run(images)
check("repaired, all %d images" % len(images), (got == want).all(), "cycles per image %d to %d" % (min(cycles), max(cycles)))

# two images queued before RUN: the second follows without a gap. Over JTAG run() is too slow for that
npu.reset()
for slot in range(2):
    npu._queue(images[slot], slot)
npu.regs.write(0, 1)
npu._wait(lambda s: (s >> 16) == 2, "two images")
gap = npu.regs.read(0x18)
got = np.array([npu._result(slot) for slot in range(2)])
check("two images back to back", (got == want[:2]).all(), "%d cycles for the second one" % gap)

# the interrupt: IRQ_F2P[0] is number 61, bit 29 of the first status register of the interrupt
# controller. That shows the line itself, nothing has to be switched on in the ARM.
def line():
    return gic.read(0xD04) >> 29 & 1


gic, seen = MMIO(0xF8F01000, 0x1000), []
for enable in (0, 4):
    npu.reset()
    npu.regs.write(0, enable | 1)
    seen.append(line())
    npu._queue(images[0], 0)
    npu._wait(lambda s: (s >> 16) == 1, "the image")
    seen.append(line())
    seen.append(npu.regs.read(IRQ) & 1)
    npu.regs.write(IRQ, 0xF)
    seen.append(line())
check("interrupt: line before, line after, cause, line cleared", seen == [0, 0, 1, 0, 0, 1, 1, 0],
      "not enabled %s, enabled %s" % (seen[:4], seen[4:]))
print("PASS" if ok else "FAILED")
sys.exit(not ok)
