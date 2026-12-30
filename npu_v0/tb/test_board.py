"""The program for the ARM, board/npu.py and board/selftest.py, unchanged, on the
simulated RTL (tb_board.sv). The module pynq is the one in fake_pynq/.
Environment: BOARD = folder of board/pack.py."""
import os
import sys
import threading
from pathlib import Path

import cocotb
import numpy as np
from cocotb.task import bridge, resume
from cocotb.triggers import ClockCycles, RisingEdge, Timer
from cocotb.utils import get_sim_time

sys.path[:0] = [os.environ["PROGRAM"], os.environ["FAKE"]]
import pynq                                                     # noqa: E402

FOLDER = Path(os.environ["BOARD"])


class Sim:
    """what fake_pynq needs, called from the thread of the program"""

    def __init__(self, dut):
        self.dut, self.tmp = dut, str(Path.cwd() / "mem.hex")
        self.now = 0.0

    @resume
    async def read(self, a):
        d = self.dut
        await ClockCycles(d.clk, 100)           # a real ARM needs about that long, too
        d.psel.value, d.penable.value, d.pwrite.value, d.paddr.value = 1, 0, 0, a
        await RisingEdge(d.clk)
        d.penable.value = 1
        await RisingEdge(d.clk)
        await Timer(1, "ns")
        v = int(d.prdata.value)
        self.now = get_sim_time("ns") * 1e-9
        d.psel.value, d.penable.value = 0, 0
        return v

    @resume
    async def write(self, a, v):
        d = self.dut
        await RisingEdge(d.clk)
        d.psel.value, d.penable.value, d.pwrite.value, d.paddr.value, d.pwdata.value = 1, 0, 1, a, v
        await RisingEdge(d.clk)
        d.penable.value = 1
        await RisingEdge(d.clk)
        d.psel.value, d.penable.value = 0, 0

    async def _file(self, signal, word, n):
        d = self.dut
        d.file.value, d.at.value, d.count.value = self.tmp.encode(), word, n
        await Timer(1, "ns")
        signal.value = 1
        await Timer(1, "ns")
        signal.value = 0
        await Timer(1, "ns")

    @resume
    async def mem_write(self, word, data):
        Path(self.tmp).write_text("\n".join("%016x" % v for v in data.tolist()))
        await self._file(self.dut.load, word, len(data))

    @resume
    async def mem_read(self, word, n):
        await self._file(self.dut.store, word, n)
        rows = [x for x in Path(self.tmp).read_text().split() if not x.startswith(("//", "@"))]
        return np.array([int(x, 16) for x in rows], np.uint64)


class SimTime:
    """time.time() for the program is the time of the simulation"""
    @staticmethod
    def time():
        return pynq.sim.now


async def program(dut, f, *a, **kw):
    import npu
    import selftest
    npu.time = selftest.time = SimTime
    pynq.sim = Sim(dut)
    pynq.next_free[0] = 0x10000
    r = await bridge(f)(*a, **kw)
    assert int(dut.errors.value) == 0, "the checks of the testbench found %d errors" % int(dut.errors.value)
    return r


@cocotb.test()
async def selftest_passes(dut):
    import selftest
    await ClockCycles(dut.clk, 20)
    assert await program(dut, selftest.main, [str(FOLDER), "--images", "3"], timeout=0.01) == 0


@cocotb.test()
async def every_layer(dut):
    from npu import Npu

    def run():
        npu = Npu(FOLDER, timeout=0.01)
        images = np.fromfile(FOLDER / "images.bin", np.uint8).reshape(-1, 3, 32, 32) ^ 0x80
        expect = (FOLDER / "expect.bin").read_bytes()
        size = npu.info["expect_bytes"]
        good = npu.wrong_layer(images[4], expect[4 * size:5 * size])
        # results of another image: the first layer must be named
        bad = npu.wrong_layer(images[4], expect[5 * size:6 * size])
        # a weight of layer 9 changed in the memory: that layer must be named, and run() must notice
        at = sum(len_ + 1 for len_ in slices(npu)[:npu.info["layers"][8]["first_slice"]]) + 6
        npu.weights[at] ^= np.uint64(0x4040404040404040)
        npu.weights.sync_to_device()
        ninth = npu.wrong_layer(images[4], expect[4 * size:5 * size])
        return good, bad, ninth
    good, bad, ninth = await program(dut, run)
    assert good is None, good
    assert bad[0]["n"] == 1, bad
    assert ninth[0]["n"] == 9, ninth


def slices(npu):
    out, w = [], np.asarray(npu.weights)
    at = 0
    while at < len(w):
        out.append(int(w[at]) & 0x7FF)
        at += out[-1] + 1
    return out


@cocotb.test()
async def errors_are_reported(dut):
    from npu import Npu, NpuError

    def run():
        npu = Npu(FOLDER, timeout=0.01)
        images = np.fromfile(FOLDER / "images.bin", np.uint8).reshape(-1, 3, 32, 32) ^ 0x80
        npu.weights[0] ^= np.uint64(1 << 60)            # header
        npu.weights.sync_to_device()
        try:
            npu.run(images[:1])
            return "no error"
        except NpuError as e:
            text = str(e)
        npu.weights[0] ^= np.uint64(1 << 60)
        npu.weights.sync_to_device()
        got, _ = npu.run(images[5:6])                   # goes on after it
        return text, got[0].tolist(), npu.info["images"][5]["result"]
    text, got, want = await program(dut, run)
    assert "header" in text and got == want, (text, got, want)
