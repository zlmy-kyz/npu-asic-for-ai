"""Driver of the NPU on the PYNQ-Z2. Needs npu.bit, npu.hwh (fpga/build.sh) and
weights.bin, layers.json (tools/convert.py) in one folder.

    npu = Npu("folder")
    results, cycles = npu.run(images)       # uint8 [n, 3, 32, 32], red, green, blue
    for layer, words in npu.layers(image):  # result of every layer, for debugging

The ARM has caches, the NPU reads and writes the DDR behind them. So every buffer is
written back before the NPU reads it, and the cached copy is dropped before the ARM
reads what the NPU has written.
"""
import hashlib
import json
import time
from pathlib import Path

import numpy as np
from pynq import MMIO, Overlay, allocate

BASE = 0x43C00000                           # fpga/build.tcl
CTRL, STATUS, WGT_ADDR, IMG_ADDR, RES_ADDR, STOP, CYCLES, IRQ, DUMP_SRC, DUMP_DST = range(0, 0x28, 4)
RUN, CLEAR = 1, 8                           # CTRL
BUSY, STOPPED, ERR_HEAD, ERR_MEM = 1, 2, 4, 8       # STATUS; bits 4-5 free places, 16-31 images done
PIXELS = 3 * 32 * 32


class NpuError(RuntimeError):
    pass


class Npu:
    def __init__(self, folder=".", timeout=2.0, download=True):
        folder = Path(folder)
        self.timeout = timeout              # seconds without any progress
        self.info = json.loads((folder / "layers.json").read_text())
        data = (folder / "weights.bin").read_bytes()
        if hashlib.sha256(data).hexdigest() != self.info["sha256"]["weights.bin"]:
            raise NpuError("weights.bin and layers.json do not belong together")
        self.overlay = Overlay(str(folder / "npu.bit"), download=download)
        self.regs = MMIO(BASE, 0x1000)
        self.weights = self._buffer(len(data) // 8)
        self.weights[:] = np.frombuffer(data, "<u8")
        self.weights.sync_to_device()
        self.img = [self._buffer(PIXELS // 8) for _ in range(2)]
        self.res = [self._buffer(10) for _ in range(2)]
        self.dump = self._buffer(max(d["words"] for d in self.info["layers"]))
        for b in self.res + [self.dump]:    # no changed lines may stay in the cache: they
            b[:] = 0                        # would be written over the results some time later
            b.sync_to_device()
        self.reset()

    @staticmethod
    def _buffer(words):
        b = allocate(shape=(words,), dtype=np.uint64)
        if b.physical_address % 128:
            raise NpuError("buffer does not start at a multiple of 128 bytes")
        return b

    def _wait(self, ready, what):
        """polls STATUS until ready(status)"""
        end = time.time() + self.timeout
        while True:
            s = self.regs.read(STATUS)
            if s & (ERR_HEAD | ERR_MEM):
                raise NpuError("wrong header: is WGT_ADDR right?" if s & ERR_HEAD else "error of the memory")
            if ready(s):
                return s
            if time.time() > end:
                raise NpuError("no progress while waiting for " + what + ", STATUS is 0x%08x" % s)

    def reset(self):
        """stops everything and forgets queued images"""
        self.regs.write(CTRL, CLEAR)
        end = time.time() + self.timeout
        while self.regs.read(CTRL) & CLEAR:
            if time.time() > end:
                raise NpuError("clear does not end: does the memory answer?")
        self.regs.write(STOP, 0)
        self.regs.write(WGT_ADDR, self.weights.physical_address)

    def _queue(self, image, slot):
        self.img[slot][:] = np.frombuffer((image ^ 0x80).tobytes(), "<u8")     # pixel - 128
        self.img[slot].sync_to_device()
        self.regs.write(IMG_ADDR, self.img[slot].physical_address)
        self.regs.write(RES_ADDR, self.res[slot].physical_address)

    def _result(self, slot):
        self.res[slot].sync_from_device()
        return np.array(self.res[slot]).view(np.int8).reshape(10, 8)[:, 0].copy()

    def run(self, images):
        """returns (int8 [n, 10], cycles of every image); the class is the argmax"""
        images = np.asarray(images, np.uint8).reshape(-1, PIXELS)
        n, queued, done, out, cycles = len(images), 0, 0, [], []
        self.reset()
        self.regs.write(CTRL, RUN)
        while done < n:
            while queued < n and queued < done + 2:             # two buffers, two places in the queue
                self._queue(images[queued], queued % 2)
                queued += 1
            s = self._wait(lambda s: (s >> 16) != done & 0xFFFF, "image %d" % done)
            for _ in range(((s >> 16) - done) & 0xFFFF):
                cycles.append(self.regs.read(CYCLES))
                out.append(self._result(done % 2))
                done += 1
        return np.array(out), cycles

    def layers(self, image):
        """stops after every layer; yields (entry of layers.json, int8 [words, 8])"""
        self.reset()
        self.regs.write(STOP, 0x80 | 1)
        self.regs.write(CTRL, RUN)
        self._queue(np.asarray(image, np.uint8).reshape(PIXELS), 0)
        for d in self.info["layers"]:
            self._wait(lambda s: s & STOPPED, "layer %d" % d["n"])
            self.regs.write(IRQ, 0xF)
            self.regs.write(DUMP_SRC, d["address"] | d["words"] << 16)
            self.regs.write(DUMP_DST, self.dump.physical_address)
            self._wait(lambda s: self.regs.read(IRQ) & 8, "the dump of layer %d" % d["n"])
            self.dump.sync_from_device()
            yield d, np.array(self.dump[:d["words"]]).view(np.int8).reshape(-1, 8).copy()
            self.regs.write(STOP, 0x100 | 0x80 | d["n"] + 1)    # go on; there is no layer 12
        self.reset()

    def wrong_layer(self, image, expect):
        """first layer whose result is not the one in expect (bytes of expect.bin for this
        image): (entry of layers.json, number of wrong bytes), or None"""
        expect = np.frombuffer(expect, np.int8)
        for d, got in self.layers(image):
            a, k = d["expect_offset"], d["channels"] * d["height"] * d["words_per_row"]
            want = expect[a:a + 8 * k].reshape(-1, 8)
            wrong = int((got[:k, :d["valid_bytes"]] != want[:, :d["valid_bytes"]]).sum())
            if wrong:
                self.reset()
                return d, wrong
        return None
