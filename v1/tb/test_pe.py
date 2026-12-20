"""cocotb tests T1-T10 for PE spec v1 ('verification plan'); defaults are the
v1 design (2-stage pipeline, acc reset). PIPE=1 RESET_MODE=ctrl gives v0.

DUT_TOP=pe       : PE itself (RTL)
DUT_TOP=pe_wrap  : measurement wrapper (RTL or gate-level netlist); the
                   golden model adds the wrapper's input register stage.
Every test compares all five outputs against the golden model on every
cycle, and also asserts the spec's checkpoint value at the end.
"""
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge, Timer

# Sample outputs SETTLE ns after the rising edge. The sky130 functional
# models give every flop UNIT_DELAY (#1 = 1 ns) of clk->Q, so sampling right
# at the edge would read the previous value in gate-level sim.
SETTLE_NS = 2

from golden import WrapModel, make_pe  # noqa

TOP = os.environ.get("DUT_TOP", "pe")
# design variant knobs (default = spec v1)
MODEL_KW = dict(reset_mode=os.environ.get("RESET_MODE", "acc"),
                pipe=int(os.environ.get("PIPE", "2")),
                csa=os.environ.get("CSA", "0") == "1")
LAT = MODEL_KW["pipe"] + (1 if TOP == "pe_wrap" else 0) + (1 if MODEL_KW["csa"] else 0)  # input -> acc, cycles
OUTS = ("a_out", "b_out", "en_out", "clr_out", "acc")


class Harness:
    def __init__(self, dut):
        self.dut = dut
        self.model = WrapModel(**MODEL_KW) if TOP == "pe_wrap" else make_pe(**MODEL_KW)
        self.checked = 0

    async def start(self):
        cocotb.start_soon(Clock(self.dut.clk, 10, unit="ns").start())
        await self.reset(3)

    def _drive(self, rst_n, a, b, en, clr):
        d = self.dut
        d.rst_n.value = rst_n
        d.a_in.value = a & 0xFF
        d.b_in.value = b & 0xFF
        d.en_in.value = en
        d.clr_in.value = clr

    def _compare(self):
        for name in OUTS:
            exp = getattr(self.model, name)
            if exp is None:
                continue
            val = getattr(self.dut, name).value
            assert val.is_resolvable, f"{name} is {val} (X/Z), expected {exp}"
            got = val.to_signed() if name in ("a_out", "b_out", "acc") else int(val)
            assert got == exp, f"{name}: got {got}, expected {exp}"
            self.checked += 1

    async def cycle(self, a=0, b=0, en=0, clr=0, rst_n=1, check=True):
        await FallingEdge(self.dut.clk)
        self._drive(rst_n, a, b, en, clr)
        await RisingEdge(self.dut.clk)
        self.model.step(rst_n, a, b, en, clr)
        await Timer(SETTLE_NS, unit="ns")
        await ReadOnly()
        if check:
            self._compare()

    async def reset(self, n=2):
        for _ in range(n):
            await self.cycle(rst_n=0, en=1, clr=1, a=5, b=7)

    async def hold(self, n, a=0, b=0, en=0, clr=0):
        """n cycles of constant input, checked only at the end (fast path)."""
        await FallingEdge(self.dut.clk)
        self._drive(1, a, b, en, clr)
        await ClockCycles(self.dut.clk, n)
        for _ in range(n):
            self.model.step(1, a, b, en, clr)
        await Timer(SETTLE_NS, unit="ns")
        await ReadOnly()
        self._compare()

    async def idle(self, n=2):
        # at least LAT-1 empty cycles so the last term has reached acc
        for _ in range(max(n, LAT - 1)):
            await self.cycle()

    async def load(self, terms):
        """One output block: first term with clr=1, rest accumulate."""
        for k, (a, b) in enumerate(terms):
            await self.cycle(a, b, en=1, clr=1 if k == 0 else 0)

    def expect_acc(self, value):
        assert self.model.acc == value, f"model acc {self.model.acc} != {value}"
        got = self.dut.acc.value.to_signed()
        assert got == value, f"dut acc {got} != {value}"


@cocotb.test()
async def t01_reset(dut):
    h = Harness(dut)
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await h.reset(3)
    assert int(dut.en_out.value) == 0 and int(dut.clr_out.value) == 0
    if MODEL_KW["reset_mode"] in ("acc", "all"):
        assert dut.acc.value.to_signed() == 0
    # release reset with idle inputs: still 0
    await h.idle(2)
    assert int(dut.en_out.value) == 0 and int(dut.clr_out.value) == 0


@cocotb.test()
async def t02_single_load(dut):
    h = Harness(dut)
    await h.start()
    await h.load([(-7, 9)])
    await h.idle()
    h.expect_acc(-63)
    # explicit latency: acc changes exactly LAT edges after the input edge
    await h.cycle(3, 4, en=1, clr=1)          # input edge (prod_q loads here)
    assert h.dut.acc.value.to_signed() == -63, "acc updated too early"
    for _ in range(LAT - 2):
        await h.cycle()
        assert h.dut.acc.value.to_signed() == -63, "acc updated too early"
    await h.cycle()                           # LAT-th edge: acc = 3*4
    h.expect_acc(12)


@cocotb.test()
async def t03_accumulate(dut):
    h = Harness(dut)
    await h.start()
    await h.load([(1, 1), (2, 0), (3, 2)])
    await h.idle()
    h.expect_acc(7)


@cocotb.test()
async def t04_en_bubble(dut):
    h = Harness(dut)
    await h.start()
    await h.load([(4, 5), (2, 3)])
    await h.idle(2)
    h.expect_acc(26)
    for a, b in [(9, 9), (-128, -128), (1, 1)]:
        await h.cycle(a, b, en=0, clr=1)  # clr must be ignored when en=0
    await h.cycle(3, 3, en=0, clr=0)
    await h.idle()
    h.expect_acc(26)
    await h.cycle(1, 2, en=1, clr=0)  # bubble in the middle of a block
    await h.idle()
    h.expect_acc(28)


@cocotb.test()
async def t05_back_to_back_blocks(dut):
    h = Harness(dut)
    await h.start()
    await h.load([(10, 10), (20, 20), (30, 30)])
    await h.load([(1, 2), (3, 4)])  # clr=1 right after last term
    await h.idle()
    h.expect_acc(14)
    await h.load([(-5, 5)])
    await h.idle()
    h.expect_acc(-25)


@cocotb.test()
async def t06_boundary_products(dut):
    h = Harness(dut)
    await h.start()
    for a, b, p in [(-128, -128, 16384), (-128, 127, -16256),
                    (127, 127, 16129), (127, -128, -16256), (0, -128, 0)]:
        await h.load([(a, b)])
        await h.idle()
        h.expect_acc(p)


@cocotb.test()
async def t07_sign_extension(dut):
    h = Harness(dut)
    await h.start()
    await h.load([(10, 10), (-1, 1)])
    await h.idle()
    h.expect_acc(99)
    await h.load([(1, 1), (-128, 127), (-1, -1)])
    await h.idle()
    h.expect_acc(1 - 16256 + 1)


@cocotb.test()
async def t08_overflow_wrap(dut):
    """acc has no preload: reach 2^31-16384 with 131071 terms of (-128)^2."""
    h = Harness(dut)
    await h.start()
    await h.cycle(-128, -128, en=1, clr=1)
    await h.hold(131070, -128, -128, en=1, clr=0)
    await h.idle()
    h.expect_acc(131071 * 16384)          # 2147467264 = 2^31 - 16384
    await h.cycle(127, 127, en=1, clr=0)  # 2147483393, still < 2^31-1
    await h.idle()
    h.expect_acc(2147483393)
    await h.cycle(-128, -128, en=1, clr=0)  # crosses 2^31-1 -> wraps
    await h.idle()
    h.expect_acc(2147483393 + 16384 - (1 << 32))
    # and back across -2^31 going down
    await h.cycle(-128, 127, en=1, clr=0)
    await h.cycle(-128, 127, en=1, clr=0)
    await h.idle()
    h.expect_acc(2147483393 + 16384 - (1 << 32) - 2 * 16256 + (1 << 32))  # wraps to +


@cocotb.test()
async def t09_forwarding(dut):
    h = Harness(dut)
    await h.start()
    rng = random.Random(9)
    for _ in range(200):  # en and clr random, forwarding must not care
        await h.cycle(rng.randint(-128, 127), rng.randint(-128, 127),
                      en=rng.randint(0, 1), clr=rng.randint(0, 1))
    for _ in range(50):   # en held 0: data must still flow
        await h.cycle(rng.randint(-128, 127), rng.randint(-128, 127),
                      en=0, clr=rng.randint(0, 1))


@cocotb.test()
async def t10_random(dut):
    seed = int(os.environ.get("T10_SEED", "20261219"))
    n = int(os.environ.get("T10_CYCLES", "100000"))
    h = Harness(dut)
    await h.start()
    rng = random.Random(seed)
    for _ in range(n):
        en = 1 if rng.random() < 0.75 else 0
        clr = 1 if rng.random() < 0.1 else 0
        await h.cycle(rng.randint(-128, 127), rng.randint(-128, 127), en=en, clr=clr)
    dut._log.info("T10: seed=%d cycles=%d compares=%d", seed, n, h.checked)
