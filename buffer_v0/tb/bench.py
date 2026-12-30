"""Testbench side of the NPU: DMA, controller and post-processing around the
buffer and the real array.

Cycle n is the time between rising edge n and rising edge n+1. Every falling
edge (the middle of a cycle) the outputs of the cycle are compared with the
model of the buffer and the requests of the cycle are driven. So in EVERY cycle
of EVERY test all outputs of the buffer are checked. While a request is not
valid its other inputs are random garbage.

The data the array works on only passes through the DUT: the post-processing
uses out_c of the array and the parameter words on in_a, and the shortcut words
come from pr_rdata.
"""
import os
import random
from collections import deque

import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge

from buf_model import BANK, H_RDY, H_RV, IN_V, OUT_V, PAR_V, PR_RV, BufModel
from check_timing import PAR_WORDS, requant, requests   # buffer_v0/calc: the model of the spec
from model import GAP

N = 8
ROW0 = 2 * N + 2             # in_last to the first out_valid (array spec)
MODE = {"s1_l": 0, "s1_c": 1, "s1_r": 2, "s2_0": 3, "s2_1": 4, "s2_2": 5, "one": 6}
FLAG_NAMES = ["out_valid", "h_ready", "h_rvalid", "pr_rvalid", "par_valid", "in_valid", "in_first", "in_last"]


def names(flags):
    return "+".join(n for i, n in enumerate(FLAG_NAMES) if flags >> (7 - i) & 1) or "none"


def words(arr):
    """bytes, last axis a multiple of 8 -> list of 64-bit words"""
    return np.ascontiguousarray(arr).astype(np.uint8).reshape(-1).view("<u8").tolist()


def map_words(x):
    """activation map (c, h, w) -> words in buffer order; lanes outside are random"""
    c, h, w = x.shape
    wd = -(-w // N)
    out = np.random.default_rng(c * h * w).integers(0, 256, (c, h, wd * N))
    out[:, :, :w] = x & 0xFF
    return words(out)


class Bench:
    def __init__(self, dut, seed=1):
        self.dut = dut
        self.wb = int(os.environ["WB"])
        self.rng = random.Random(seed)
        self.m = BufModel(self.wb)
        self.cyc = -1
        self.known = False       # outputs are defined after the first reset cycle
        self.f = 0               # flags of this cycle
        self.in_a = self.in_b = self.pr_rdata = None
        self.h_rx = []           # all data words the DMA port returned
        self.compared = self.unknown = 0
        self.driven = {}
        self.fall = FallingEdge(dut.clk)
        self.new_junk = True     # new garbage in every cycle, not only when a port goes idle
        self.pad = 0

    async def start(self):
        Clock(self.dut.clk, 10, unit="ns").start()
        await self.reset(3)          # no edge has seen rst_n = 0 after the first call
        self.sva0 = self._sva()
        await self.idle(1)

    def _put(self, name, value):
        if self.driven.get(name) != value:
            self.driven[name] = value
            getattr(self.dut, name).value = value

    async def sample(self):
        """Next cycle: check all outputs of the buffer."""
        await self.fall
        self.cyc += 1
        t, dut = self.cyc, self.dut
        self.f = f = int(dut.flags.value)
        if not self.known:
            return
        e = self.m.exp.pop(t, None)
        want = (e[0] if e else 0) | (H_RDY if self.m.hold is None else 0)
        got = f & ~OUT_V
        if not f & IN_V:
            got &= ~3            # in_first / in_last only count with in_valid
        assert got == want, f"cycle {t}: outputs {names(got)}, expected {names(want)}"
        if e is None:
            return
        if want & (IN_V | PAR_V):
            self.in_a = self._data("in_a", e[1])
            if want & IN_V:
                self.in_b = self._data("in_b", e[2])
        if want & PR_RV:
            self.pr_rdata = self._data("pr_rdata", e[3])
        if want & H_RV:
            self.h_rx.append(self._data("h_rdata", e[4]))

    def _data(self, name, want):
        got = int(getattr(self.dut, name).value)
        if want is None:
            self.unknown += 1
        else:
            self.compared += 1
            assert got == want, f"cycle {self.cyc}: {name} is {got:016x}, expected {want:016x}"
        return got

    def drive(self, ar=None, it=None, pr=None, pw=None, h=None, rst_n=1):
        g, put, junk = self.rng.getrandbits, self._put, self.new_junk
        put("rst_n", rst_n)
        if ar is not None:
            put("ar_ctl", 1 << 13 | ar[0] << 12 | (g(12) if ar[1] is None else ar[1]))
        elif junk or self.driven["ar_ctl"] >> 13:
            put("ar_ctl", g(13))
        if it is not None:
            put("it_ctl", 1 << 20 | it[0] << 19 | it[3] << 18 | it[4] << 17 | it[2] << 14 | it[1])
        elif junk or self.driven["it_ctl"] >> 20:
            put("it_ctl", g(20))
        if pr is not None:
            put("pr_ctl", 1 << 12 | pr)
        elif junk or self.driven["pr_ctl"] >> 12:
            put("pr_ctl", g(12))
        if pw is not None:
            put("pw_ctl", 1 << 12 | pw[0])
            put("pw_data", pw[1])
        elif junk or self.driven["pw_ctl"] >> 12:
            put("pw_ctl", g(12))
            put("pw_data", g(64))
        if h is not None:
            put("h_ctl", 1 << 16 | h[0] << 15 | h[1] << 14 | h[2])
            put("h_wdata", h[3] if h[0] else g(64))
        elif junk or self.driven["h_ctl"] >> 16:
            put("h_ctl", g(16))
            put("h_wdata", g(64))
        put("pad_val", self.pad)
        if rst_n:
            self.m.process(self.cyc, ar, it, pr, pw, h, self.pad)
        else:
            self.known = True
            self.m.reset()

    async def cycle(self, **kw):
        await self.sample()
        self.drive(**kw)

    async def idle(self, n):
        for _ in range(n):
            await self.cycle()

    async def reset(self, n=1):
        """n reset cycles with random requests, which must be ignored"""
        g = self.rng.getrandbits
        for _ in range(n):
            await self.sample()
            self.drive(ar=(g(1), g(12)), it=(g(1), g(14), g(3), g(1), g(1)), pr=g(12),
                       pw=(g(12), g(64)), h=(g(1), g(1), g(14), g(64)), rst_n=0)

    # ---- plain DMA transfers, 2 cycles per word ----
    async def dma(self, reqs):
        """reqs: (we, sel, addr, data); returns the data words read"""
        start = len(self.h_rx)
        for q in reqs:
            await self.sample()
            while not self.f & H_RDY:
                self.drive()
                await self.sample()
            self.drive(h=q)
        await self.idle(6)
        return self.h_rx[start:]

    def _sva(self):
        b = self.dut.u_buf
        return int(b.u_bank_sva.err.value), int(b.u_rst_sva.err.value), int(self.dut.u_array.u_gap_sva.err.value)

    def sva_errors(self):
        """(bank rule, reset values, in_last gap) failures since the start of this
        test. The counters run over the whole simulation, i.e. over all tests."""
        return tuple(x - y for x, y in zip(self._sva(), self.sva0))

    async def finish(self, sva=(0, 0, 0)):
        await self.idle(8)
        assert not self.m.exp and self.m.hold is None, "something is still in flight"
        assert self.sva_errors() == sva, f"assertions failed (bank, reset, gap): {self.sva_errors()}"
        self.dut._log.info(f"WB={self.wb}: {self.cyc + 1} cycles, {self.compared} data words compared, "
                           f"{self.unknown} not defined")


class Dma:
    """Works through a queue of jobs. A job is a list of requests; it may start
    when ok() is true and is in `done` once its last request has been done."""

    def __init__(self, b, gap=2):
        self.b, self.gap = b, gap      # gap: cycles per word, or a function
        self.jobs, self.pos = deque(), 0
        self.cur = self.sent = None    # request on the port / taken, not done yet
        self.next_ok = 0
        self.done = set()

    def add(self, name, reqs, ok=None):
        self.jobs.append((name, reqs, ok))

    def step(self, t):
        ready = self.b.f & H_RDY
        if self.sent and ready:        # the request was done in the cycle before
            self.sent = None
            self.next_ok = t - 2 + (self.gap() if callable(self.gap) else self.gap)
            if self.pos == len(self.jobs[0][1]):
                self.done.add(self.jobs.popleft()[0])
                self.pos = 0
        if self.cur is None and not self.sent and self.jobs and t >= self.next_ok:
            _, reqs, ok = self.jobs[0]
            if ok is None or ok():
                self.cur = reqs[self.pos]
                self.pos += 1
        h = self.cur
        if h and ready:                # taken in this cycle
            self.sent, self.cur = h, None
        return h


class Ctrl:
    """Controller for one layer: order and cycles as in the spec."""

    def __init__(self, npu, l, rbase, wbase, slice_addr, slice_ready, src_ready, slice_end, start):
        self.npu, self.l, self.wbase = npu, l, wbase
        self.slice_addr, self.slice_ready = slice_addr, slice_ready
        self.src_ready, self.slice_end = src_ready, slice_end
        self.reqs = requests(l, rbase)
        self.nxt = next(self.reqs)
        self.items = {}                         # cycle -> item
        self.par, self.par_i = deque([(0, start)]), 0  # (slice, first cycle its parameters may be read)
        self.last_l = -GAP
        self.wdo = -(-l.wo // N)
        # 1x1 layers have an empty cycle after every item; that is enough for the
        # 9 parameter words if K >= 16
        self.no_slot = l.kw == 1 and l.kind != "fc" and l.k >= 16

    def step(self, t):
        l, g_ = self.l, self.npu.b.rng.getrandbits
        ar = it = None
        item = self.items.pop(t, None)
        if item:
            g, y, xg, k, mode = item
            last = k == l.k - 1
            it = (0, self.slice_addr(g) + k, MODE[mode], int(k == 0), int(last))
            if last:
                self.last_l = t + 3
                end = y == l.ho - 1 and xg == self.wdo - 1
                self.npu.pp.block(self.last_l, g, y, xg)
                if end:
                    self.slice_end(g, t)
                    if g + 1 < l.ch_groups:     # the old ones are used until the last row is done
                        self.par.append((g + 1, self.last_l + 3 * N + 2))
        elif self.par and t >= self.par[0][1] and self.slice_ready(self.par[0][0]):
            g = self.par[0][0]
            it = (1, self.slice_addr(g) + l.k + self.par_i, g_(3), g_(1), g_(1))
            if self.par_i == 0:
                self.npu.pp.par_tags.append(g)
            self.par_i += 1
            if self.par_i == PAR_WORDS:
                self.par.popleft()
                self.par_i = 0
        slot = self.par and not self.no_slot and t + 1 >= self.par[0][1] and self.slice_ready(self.par[0][0])
        if self.nxt and not slot and not self.npu.stall():
            addr, item = self.nxt
            if (item is None or (self.slice_ready(item[0]) and
                                 (item[3] < l.k - 1 or t + 4 >= self.last_l + GAP))) and self.src_ready():
                ar = (int(addr is None), addr)
                if item:
                    self.items[t + self.npu.item_delay] = item
                self.nxt = next(self.reqs, None)
        return ar, it

    @property
    def busy(self):
        return self.nxt or self.items


class PostProc:
    """Simplified post-processing: bias, multiply, shift, shortcut, clip."""

    def __init__(self, npu, l, wbase, add, ref, lo):
        self.npu, self.l, self.wbase, self.add, self.lo = npu, l, wbase, add, lo
        self.want = map_words(ref)             # expected words of the output map
        w = l.wo % N
        self.mask = (1 << 8 * w) - 1 if w else (1 << 64) - 1
        self.wdo = -(-l.wo // N)
        self.rows = deque()                    # (cycle, row, slice, address or None)
        self.reads, self.writes = {}, {}       # cycle -> address / (address, row values)
        self.fifo = deque()                    # shortcut words
        self.par = bytearray(PAR_WORDS * N)
        self.par_n, self.par_tags, self.tag = 0, deque(), None
        self.written = 0

    def block(self, l_cyc, g, y, xg):
        """a block whose in_last is on the array port in cycle l_cyc"""
        l, npu = self.l, self.npu
        for q in range(N):
            i = N - 1 - q
            ch, t = g * N + i, l_cyc + ROW0 + q
            a = self.wbase + (ch * l.ho + y) * self.wdo + xg if ch < l.cout else None
            self.rows.append((t, i, g, a))
            if self.add and a is not None:
                self.reads[t + npu.pp_lat - npu.sr_lead] = a

    def step(self, t):
        b = self.npu.b
        f = b.f
        if f & PAR_V:
            if self.par_n % PAR_WORDS == 0:
                self.tag = self.par_tags.popleft()
            i = self.par_n % PAR_WORDS
            self.par[8 * i:8 * i + 8] = b.in_a.to_bytes(8, "little")
            self.par_n += 1
        if f & PR_RV:
            self.fifo.append(np.frombuffer(b.pr_rdata.to_bytes(8, "little"), np.int8).astype(np.int64))
        want = bool(self.rows) and self.rows[0][0] == t
        assert bool(f & OUT_V) == want, f"cycle {t}: out_valid of the array is {bool(f & OUT_V)}, expected {want}"
        if want:
            _, i, g, a = self.rows.popleft()
            assert int(b.dut.out_row.value) == i, f"cycle {t}: wrong out_row"
            if a is not None:
                assert self.tag == g and self.par_n % PAR_WORDS == 0, \
                    f"cycle {t}: row of slice {g}, but the parameters are not those of slice {g}"
                acc = np.frombuffer(int(b.dut.out_c.value).to_bytes(32, "little"), "<i4")
                bias, mult = (int.from_bytes(self.par[o + 4 * i:o + 4 * i + 4], "little", signed=True) for o in (0, 32))
                self.writes[t + self.npu.pp_lat] = (a, requant(acc, bias, mult, self.par[64 + i], self.lo))
        pr = self.reads.pop(t, None)
        pw = self.writes.pop(t, None)
        if pw:
            a, v = pw
            if self.add:
                assert self.fifo, f"cycle {t}: the shortcut word is late"
                v = np.clip(v + self.fifo.popleft(), self.lo, 127)
            v = int.from_bytes(v.astype(np.int8).tobytes(), "little")
            n = a - self.wbase
            assert (v ^ self.want[n]) & self.mask == 0, (
                f"cycle {t}: {self.l.name}: result word {n} is {v & self.mask:016x}, "
                f"direct convolution gives {self.want[n] & self.mask:016x}")
            self.written += 1
            pw = (a, v)
        return pr, pw

    @property
    def busy(self):
        return self.rows or self.writes


class Npu:
    """Everything around the DUT, advanced by one cycle with tick()."""

    def __init__(self, b, gap=2, pp_lat=4):
        self.b, self.dma = b, Dma(b, gap)
        self.pp_lat, self.sr_lead, self.item_delay = pp_lat, 8, 1
        self.ctrl = self.pp = None
        self.stall = lambda: False             # true = no activation request in this cycle
        self.side = None                       # extra pr / pw requests between layers

    async def tick(self):
        b = self.b
        await b.sample()
        t = b.cyc
        h = self.dma.step(t)
        ar = it = pr = pw = None
        if self.ctrl:
            ar, it = self.ctrl.step(t)
            pr, pw = self.pp.step(t)
        elif self.side:
            pr, pw = self.side(t)
        b.drive(ar, it, pr, pw, h)

    async def drain_dma(self):
        while self.dma.jobs or self.dma.sent:
            await self.tick()

    async def layer(self, l, rbase, wbase, add, ref, pad, lo, slice_addr, slice_ready=lambda g: True,
                    src_ready=lambda: True, slice_end=lambda g, t: None, stop_at=None):
        """Run one layer, every result word is compared with ref when it is
        written. Returns the cycles; stop_at: leave after that many cycles."""
        t0 = self.b.cyc + 1
        self.b.pad = pad & 0xFF
        self.pp = PostProc(self, l, wbase, add, ref, lo)
        self.ctrl = Ctrl(self, l, rbase, wbase, slice_addr, slice_ready, src_ready, slice_end, t0)
        limit = 40 * l.cycles() + 200_000
        while self.ctrl.busy or self.pp.busy:
            await self.tick()
            if self.b.cyc - t0 == stop_at:
                return None
            assert self.b.cyc - t0 < limit, f"{l.name} does not end"
        assert self.pp.written == l.cout * l.ho * self.pp.wdo
        self.ctrl = None
        return self.b.cyc + 1 - t0


def dma_writes(sel, base, ws):
    return [(1, sel, base + i, w) for i, w in enumerate(ws)]


def dma_reads(sel, base, n):
    return [(0, sel, base + i, 0) for i in range(n)]


assert BANK == 1024
