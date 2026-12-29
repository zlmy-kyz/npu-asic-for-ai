"""cocotb tests A1-A10 of the array spec v0.1 (RTL, or gate-level netlist).

Cycle n is the time between rising edge n and rising edge n+1. Every falling
edge (the middle of a cycle) the outputs of the cycle are compared with the
golden model and the inputs of the cycle are driven. So in EVERY cycle of
EVERY test out_valid is checked, and out_row / out_c whenever it must be 1.

While in_valid = 0 the other inputs are random garbage, in_first and in_last
included: the array has to ignore them.

Environment: N (array size of the DUT), A10_BLOCKS (default 1000), TESTS (e.g.
a03,a10; default all), GLS=1 for a netlist (no internal checkers, so A9 is
skipped).
"""
import os
import random

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge

from golden import Block, matmul32, min_gap, out_schedule, unpack32

N = int(os.environ.get("N", "8"))
GLS = os.environ.get("GLS", "0") == "1"
A10_BLOCKS = int(os.environ.get("A10_BLOCKS", "1000"))
SEED = 20261220
GAP = min_gap(N)
TESTS = [x for x in os.environ.get("TESTS", "").lower().split(",") if x]


def test(name, skip=False):
    return cocotb.test(skip=skip or bool(TESTS and name not in TESTS))


def rand_block(rng, k, style="uniform"):
    raw = np.frombuffer(rng.randbytes(2 * N * k), dtype=np.int8)
    if style == "extreme":
        raw = np.where(raw < 0, -128, 127).astype(np.int8)
    elif style == "small":
        raw = (raw % 4 - 2).astype(np.int8)
    return Block(raw[:N * k].reshape(N, k), raw[N * k:].reshape(k, N))


def const_block(k, a, b):
    return Block(np.full((N, k), a, np.int8), np.full((k, N), b, np.int8))


class Bench:
    def __init__(self, dut, seed=SEED):
        self.dut = dut
        self.rng = random.Random(seed)
        self.cyc = -1            # current cycle
        self.known = False       # outputs are defined after the first reset cycle
        self.exp = {}            # cycle -> (row, packed row, block number)
        self.last_cycle = None   # cycle of the latest in_last
        self.nblk = 0
        self.rows_checked = 0
        self.valid_cycles = []   # cycles with out_valid = 1 as seen on the DUT
        self.driven = {}
        self.sva_base = (0, 0)
        self.rst_base = 0

    async def start(self):
        cocotb.start_soon(Clock(self.dut.clk, 10, unit="ns").start())
        await self.reset(1)      # drives rst_n = 0; no edge has seen it yet
        self.rst_base = self._reset_count()
        await self.reset(2)
        self.sva_base = self._sva_counts()

    def _put(self, name, value):
        if self.driven.get(name) != value:
            self.driven[name] = value
            getattr(self.dut, name).value = value

    def _check(self):
        e = self.exp.pop(self.cyc, None)
        if not self.known:
            return
        ov = self.dut.out_valid.value
        if ov == 1:
            self.valid_cycles.append(self.cyc)
        if e is None:
            assert ov == 0, f"cycle {self.cyc}: out_valid is {ov}, expected 0"
            return
        row, val, blk = e
        assert ov == 1, f"cycle {self.cyc}: out_valid is {ov}, expected 1 (block {blk} row {row})"
        got_row = self.dut.out_row.value
        assert got_row.is_resolvable and int(got_row) == row, \
            f"cycle {self.cyc}: out_row is {got_row}, expected {row} (block {blk})"
        got = self.dut.out_c.value
        assert got.is_resolvable, f"cycle {self.cyc}: out_c has X/Z (block {blk} row {row}): {got}"
        got = int(got)
        assert got == val, (f"cycle {self.cyc}: block {blk} row {row}: got {unpack32(got, N)}, "
                            f"expected {unpack32(val, N)}")
        self.rows_checked += 1

    async def cycle(self, a=None, b=None, valid=0, first=None, last=None, rst_n=1):
        """Check the outputs of the next cycle and drive its inputs. None = garbage."""
        await FallingEdge(self.dut.clk)
        self.cyc += 1
        self._check()
        g = self.rng.getrandbits
        self._put("rst_n", rst_n)
        self._put("in_valid", valid)
        self._put("in_a", g(8 * N) if a is None else a)
        self._put("in_b", g(8 * N) if b is None else b)
        self._put("in_first", g(1) if first is None else first)
        self._put("in_last", g(1) if last is None else last)
        if not rst_n:            # everything in flight is dropped
            self.known = True
            self.exp.clear()
            self.last_cycle = None

    async def reset(self, n=1):
        for _ in range(n):
            await self.cycle(valid=1, rst_n=0)

    async def idle(self, n):
        for _ in range(n):
            await self.cycle()

    async def send(self, blk, bubbles=0, min_distance=GAP, stop_after=None):
        """Send one block with the given number of empty cycles spread inside it.
        Empty cycles are put in front if in_last would come too early.
        stop_after: send only that many terms (the block stays unfinished)."""
        total = blk.k + bubbles
        if self.last_cycle is not None:
            await self.idle(max(0, self.last_cycle + min_distance - (self.cyc + total)))
        # a bubble position p means: empty cycle before term p (1 <= p < K)
        pos = sorted(self.rng.randrange(1, blk.k) for _ in range(bubbles)) if blk.k > 1 else []
        if blk.k == 1:
            await self.idle(bubbles)
        for k in range(blk.k if stop_after is None else stop_after):
            while pos and pos[0] == k:
                pos.pop(0)
                await self.cycle()
            await self.cycle(blk.in_a[k], blk.in_b[k], 1, int(k == 0), int(k == blk.k - 1))
        if stop_after is None:
            self.last_cycle = self.cyc
            for c, row in out_schedule(N, self.cyc):
                assert c not in self.exp, "golden model: two blocks overlap on the output"
                self.exp[c] = (row, blk.rows[row], self.nblk)
            self.nblk += 1

    def _sva_counts(self):
        if GLS:
            return 0, 0
        d = self.dut
        return int(d.u_gap_sva.err.value), sum(
            int(d.g_row[i].g_col[j].u_pe.u_ld_sva.err.value) for i in range(N) for j in range(N))

    def sva_errors(self):
        """(gap rule, load/drain conflict) failures counted since this test started.
        The checkers count over the whole simulation, i.e. over all tests."""
        return tuple(x - y for x, y in zip(self._sva_counts(), self.sva_base))

    def _reset_count(self):
        if GLS:
            return 0
        d = self.dut
        chk = [d.u_rst_sva, d.u_drain.u_rst_sva]
        chk += [d.g_skew[i].g_dly.u_ctl.u_rst_sva.u_chk for i in range(1, N)]
        chk += [d.g_row[i].g_col[j].u_pe.u_rst_sva for i in range(N) for j in range(N)]
        return sum(int(c.err.value) for c in chk)

    async def finish(self, sva=True):
        """Wait for all results, then make sure nothing else comes out."""
        await self.idle(4 * N + 4)
        assert not self.exp, f"{len(self.exp)} rows never became due"
        not_reset = self._reset_count() - self.rst_base
        assert not_reset == 0, f"reset assertions failed {not_reset}x: a register is not 0 after a reset"
        if sva:
            assert self.sva_errors() == (0, 0), f"assertions failed (gap, load/drain): {self.sva_errors()}"
        self.dut._log.info(f"N={N}: {self.nblk} blocks, {self.rows_checked} rows compared, {self.cyc + 1} cycles")


@test("a01", skip=N != 3)
async def a01_lecture_example(dut):
    t = Bench(dut)
    await t.start()
    blk = Block([[1, 2, 3], [4, 5, 6], [7, 8, 9]], [[1, 0, 2], [0, 1, 1], [2, 1, 0]])
    assert blk.c.tolist() == [[7, 5, 4], [16, 11, 13], [25, 17, 22]]  # value from the spec
    await t.send(blk)
    await t.finish()
    assert t.rows_checked == 3


@test("a02")
async def a02_k1_outer_product(dut):
    t = Bench(dut)
    await t.start()
    for _ in range(10):
        blk = rand_block(t.rng, 1)
        assert (blk.c == np.outer(blk.a[:, 0].astype(int), blk.b[0].astype(int))).all()
        await t.send(blk)
    await t.finish()
    assert t.rows_checked == 10 * N


@test("a03")
async def a03_single_block_latency(dut):
    t = Bench(dut)
    await t.start()
    first_out = {2: 6, 3: 8, 8: 18}[N]   # L+18 for N = 8, written out on purpose
    for k in (8, 576):
        t.valid_cycles.clear()
        start = t.cyc + 1
        await t.send(rand_block(t.rng, k))
        last = t.last_cycle
        await t.finish()
        assert t.valid_cycles == list(range(last + first_out, last + first_out + N))
        # first term in -> last row out: K + 25 cycles for N = 8
        assert t.valid_cycles[-1] - start + 1 == k + 3 * N + 1
        dut._log.info(f"K={k}: first row in cycle L+{t.valid_cycles[0] - last}, last in L+{t.valid_cycles[-1] - last}")


@test("a04")
async def a04_back_to_back(dut):
    t = Bench(dut)
    await t.start()
    start = t.cyc + 1
    for _ in range(20):
        await t.send(rand_block(t.rng, GAP))
    assert t.cyc + 1 - start == 20 * GAP, "there were idle cycles between the blocks"
    await t.finish()
    assert t.rows_checked == 20 * N


@test("a05")
async def a05_short_blocks(dut):
    t = Bench(dut)
    await t.start()
    for where in ("between", "inside", "mixed"):
        for k in range(1, GAP):
            fill = {"between": 0, "inside": GAP - k, "mixed": t.rng.randint(0, GAP - k)}[where]
            await t.send(rand_block(t.rng, k), bubbles=fill)
    await t.finish()
    assert t.rows_checked == 3 * (GAP - 1) * N


@test("a06")
async def a06_random_bubbles(dut):
    t = Bench(dut)
    await t.start()
    for k in (2, GAP, 40, 100, 200):
        blk = rand_block(t.rng, k)        # same data without and with empty cycles
        for bubbles in (0, 1, k // 4, k, 3 * k):
            await t.send(blk, bubbles=bubbles)
    await t.finish()


@test("a07")
async def a07_boundary_values(dut):
    t = Bench(dut)
    await t.start()
    for a in (-128, 127):
        for b in (-128, 127):
            await t.send(const_block(64, a, b))
    sign = np.where(np.add.outer(np.arange(N), np.arange(64)) % 2, -128, 127)
    await t.send(Block(sign, sign.T))     # alternating signs
    await t.send(Block(sign, -1 - sign.T))
    for _ in range(4):
        await t.send(rand_block(t.rng, 64, "extreme"))
    # one term more than 2^17: the sum passes 2^31-1 and wraps
    wrap = const_block(131073, -128, -128)
    assert (wrap.c == -2147467264).all()  # value from the spec
    await t.send(wrap)
    await t.send(rand_block(t.rng, GAP))  # and the next block is clean again
    await t.finish()


@test("a08")
async def a08_reset_while_running(dut):
    """Reset in every phase of a block: while terms arrive, while the read-out
    is pending, and in every cycle of the read-out."""
    t = Bench(dut)
    await t.start()
    k = GAP
    for cycles in (1, 2):
        for sent in range(1, k):
            await t.send(rand_block(t.rng, k), stop_after=sent)
            await t.reset(cycles)
            await t.send(rand_block(t.rng, k))        # starts right after the reset
        for wait in range(0, 3 * N + 3):
            await t.send(rand_block(t.rng, k))
            await t.idle(wait)
            await t.reset(cycles)
            if wait % 2:
                await t.idle(4 * N)                   # nothing may come out
            await t.send(rand_block(t.rng, k))
    await t.finish()


@test("a09", skip=GLS)
async def a09_gap_assertions(dut):
    t = Bench(dut)
    await t.start()
    for _ in range(5):                                # exactly at the limit: allowed
        await t.send(rand_block(t.rng, 1))
    await t.finish()
    assert t.sva_errors() == (0, 0)
    for _ in range(2):                                # one cycle too close
        await t.send(rand_block(t.rng, 1), min_distance=GAP - 1)
        t.exp.clear()                                 # results are not defined here
        t.known = False
    await t.idle(4 * N + 4)
    gap, conflict = t.sva_errors()
    dut._log.info(f"rule broken once by one cycle: gap assertion {gap}x, load/drain assertion {conflict}x")
    assert gap == 1 and conflict >= 1, (gap, conflict)
    await t.reset(2)                                  # and the array recovers
    await t.send(rand_block(t.rng, GAP))
    await t.finish(sva=False)
    assert t.sva_errors() == (gap, conflict)


@test("a10")
async def a10_random_regression(dut):
    t = Bench(dut)
    await t.start()
    r = t.rng
    for _ in range(A10_BLOCKS):
        k = r.randint(1, 600)
        blk = rand_block(r, k, r.choice(("uniform",) * 8 + ("extreme", "small")))
        await t.send(blk, bubbles=r.choice((0, 0, 0, r.randint(0, 8), r.randint(0, k))))
        if r.random() < 0.3:
            await t.idle(r.randint(1, 40))
    await t.finish()
    assert t.rows_checked == A10_BLOCKS * N
