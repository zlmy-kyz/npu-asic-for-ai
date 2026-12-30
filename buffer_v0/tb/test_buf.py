"""cocotb tests B1-B10 of the buffer spec v0.2, buffer + real array (tb_buf.sv).

Expected values: the outputs of the buffer come from buf_model.py (the timing and
alignment tables of the spec), the results of a layer from a direct convolution
(reference() in calc/check_timing.py). See bench.py for what is checked in every
cycle.

Environment: WB (weight banks of the DUT), TESTS (e.g. b01,b03; default all),
LAYERS (B4, B10: layer names, default all), SEED and COUNT (B9), DMA_GAP (B5:
cycles per 64-bit word, default 2), BREAK (a mistake of the testbench itself, to
show that B4 / B5 notice it).
"""
import os

import cocotb
import numpy as np

import check_timing as ct
from bench import MODE, Bench, Dma, Npu, dma_reads, dma_writes, map_words, words
from buf_model import BANK, H_RDY, H_RV, IN_F, IN_L, IN_V, PAR_V, PR_RV
from check_timing import FLOW, IMG_AFTER_SLICE, MAP, PAR_WORDS, Weights, reference, requests
from model import Layer, pad_left, resnet8

WB = int(os.environ["WB"])
TESTS = [x for x in os.environ.get("TESTS", "").lower().split(",") if x]
LAYERS = [x for x in os.environ.get("LAYERS", "").split(",") if x]
SEED = int(os.environ.get("SEED", "1"))
COUNT = int(os.environ.get("COUNT", "12"))
DMA_GAP = int(os.environ.get("DMA_GAP", "2"))
BREAK = os.environ.get("BREAK", "")
NET = {l.name: l for l in resnet8()}
LO = -128


def test(name, skip=False):
    return cocotb.test(skip=skip or bool(TESTS and name not in TESTS))


def unique(sel, addr):
    """a different 64-bit word for every word of the buffer (the factor is odd)"""
    return ((sel << 14 | addr) + 1) * 0x9E3779B97F4A7C15 & (1 << 64) - 1


def shuffled(rng, n):
    x = list(range(n))
    rng.shuffle(x)
    return x


# ---------------------------------------------------------------- B1, B2
@test("b01")
async def b01_dma_fill_and_read_back(dut):
    b = Bench(dut)
    await b.start()
    na, nw = 4 * BANK, WB * BANK
    # address bits above the memory are random: they must be ignored
    spare = 14 if WB > 8 else 13 if WB > 4 else 12 if WB > 2 else 11

    def hi(sel):
        k = 12 if sel == 0 else spare
        return b.rng.getrandbits(14 - k) << k if k < 14 else 0
    await b.dma([(1, 0, a | hi(0), unique(0, a)) for a in range(na)] +
                [(1, 1, a | hi(1), unique(1, a)) for a in range(nw)])
    oa, ow = shuffled(b.rng, na), shuffled(b.rng, nw)
    got = await b.dma([(0, 0, a | hi(0), 0) for a in oa] + [(0, 1, a | hi(1), 0) for a in ow])
    assert got == [unique(0, a) for a in oa] + [unique(1, a) for a in ow]
    # the same words through the other ports, one per cycle
    for a in oa:
        await b.cycle(pr=a)
    for a in ow:
        await b.cycle(it=(1, a, 0, 0, 0))
    for i in range(na + 1):
        await b.cycle(ar=(0, oa[i]) if i < na else None, it=(0, ow[i % nw], 6, 1, 0) if i else None)
    # written by the post-processing, read by the DMA
    for a in oa:
        await b.cycle(pw=(a, unique(2, a)))
    assert await b.dma(dma_reads(0, 0, na)) == [unique(2, a) for a in range(na)]
    await b.finish()
    assert b.unknown <= 8          # only while the window fills up
    assert b.m.dma_reads == 2 * na + nw


@test("b02")
async def b02_latency(dut):
    """Looks at the pins only, the model is not used for what is expected here."""
    b = Bench(dut)
    await b.start()
    old, new = 0x0123456789ABCDEF, 0xFEDCBA9876543210

    async def watch(flag, n=8):
        """flags of the n cycles from now on: offsets at which `flag` is 1"""
        seen = []
        for i in range(1, n + 1):
            await b.cycle()
            if b.f & flag:
                seen.append(i)
        return seen

    for bank in range(4):
        a = bank * BANK + 17 * bank + 5
        await b.dma([(1, 0, a, old), (1, 0, a ^ 1, old), (1, 1, bank % WB * BANK + 9, old)])
        # one read per port, counted from the request cycle
        await b.cycle(pr=a)
        assert await watch(PR_RV) == [3] and b.pr_rdata == old
        await b.cycle(it=(1, bank % WB * BANK + 9, 0, 1, 1))
        assert await watch(PAR_V) == [3] and b.in_a == old
        await b.cycle(ar=(0, a))
        await b.cycle(it=(0, bank % WB * BANK + 9, 6, 1, 1))   # the cycle after the word
        assert await watch(IN_V) == [3] and b.in_a == old and b.in_b == old
        await b.cycle(it=(0, 9, 0, 1, 0))
        assert await watch(IN_F) == [3]
        await b.idle(10)               # the array wants 22 cycles between two in_last
        await b.cycle(it=(0, 9, 0, 0, 1))
        assert await watch(IN_L) == [3]
        await b.idle(10)
        # DMA: taken in cycle t, done in t+1, data 3 later; ready again in t+2
        await b.cycle(h=(0, 0, a, 0))
        n = len(b.h_rx)
        ready = []
        valid = []
        for i in range(1, 8):
            await b.cycle()
            ready.append(bool(b.f & H_RDY))
            valid.append(bool(b.f & H_RV))
        assert ready == [False] + [True] * 6 and valid == [False] * 3 + [True] + [False] * 3
        assert b.h_rx[n:] == [old]
        # new value in the cycle after the write, on all three read ports
        await b.cycle(pw=(a, new))
        await b.cycle(pr=a)
        await watch(0)
        assert b.pr_rdata == new
        await b.cycle(pw=(a, old))
        await b.cycle(ar=(0, a))
        await b.cycle(it=(0, 9, 6, 1, 0))
        await watch(0)
        assert b.in_b == old
        await b.cycle(pw=(a, new), h=(0, 0, a, 0))             # the DMA reads in the next cycle
        await watch(0)
        assert b.h_rx[-1] == new
        await b.cycle(h=(1, 0, a, old))
        await b.cycle()
        await b.cycle(pr=a)
        await watch(0)
        assert b.pr_rdata == old
        # a write does not come before a read of the cycle before
        await b.cycle(pr=a)
        await b.cycle(pw=(a, new))
        await watch(0)
        assert b.pr_rdata == old
        # one word per cycle without a break
        await b.dma(dma_writes(0, bank * BANK + 100, [unique(0, i) for i in range(20)]))
        for i in range(20):
            await b.cycle(pr=bank * BANK + 100 + i)
        assert len(await watch(PR_RV)) == 3
    await b.finish()


# ---------------------------------------------------------------- B3
@test("b03")
async def b03_alignment(dut):
    """in_b of every term against the padded image itself (no window, no words)."""
    b = Bench(dut)
    await b.start()
    rng = np.random.default_rng(3)
    shapes = [Layer("s1", "conv", 4, 24, 2, 3, 3, 1, 8), Layer("s1n", "conv", 3, 8, 1, 3, 3, 1, 8),
              Layer("s2", "conv", 6, 32, 2, 3, 3, 2, 8), Layer("s2n", "conv", 4, 16, 1, 3, 3, 2, 8),
              Layer("1x1", "conv", 4, 32, 2, 1, 1, 2, 8), Layer("fc", "fc", 1, 1, 30, 1, 1, 1, 8)]
    await b.dma(dma_writes(1, 0, [unique(1, a) for a in range(64)]))
    modes, terms = set(), 0
    for l in shapes:
        for pad in (-128, -7, 0, 1, 127):
            x = rng.integers(-128, 128, (l.cin, l.h, l.w))
            ws = map_words(x)
            base = int(rng.integers(0, 4 * BANK - len(ws)))
            await b.dma(dma_writes(0, base, ws))
            pt, pl = pad_left(l.h, l.kh, l.stride), pad_left(l.w, l.kw, l.stride)
            big = np.full((l.cin, l.h + 2 * l.kh, l.w + 2 * l.kw + 8), pad)
            big[:, pt:pt + l.h, pl:pl + l.w] = x
            lanes = min(8, l.wo)
            want, item, reqs = [], None, list(requests(l, base))
            b.pad = pad & 0xFF

            def compare():
                if b.f & IN_V and want:
                    w = want.pop(0)
                    got = np.frombuffer(b.in_b.to_bytes(8, "little"), np.int8)[:lanes]
                    assert (got == w[1]).all(), f"{l.name} pad {pad}, slice/row/word/term/mode {w[0]}: {got}, expected {w[1]}"
            for addr, nxt in reqs + [(None, None)]:
                while True:                          # now and then both streams pause
                    await b.sample()
                    compare()
                    it = None
                    if item:
                        _, y, xg, k, mode = item
                        c, dy, dx = np.unravel_index(k, (l.cin, l.kh, l.kw))
                        px = big[c, y * l.stride + dy, xg * 8 * l.stride + dx:][:lanes * l.stride:l.stride]
                        want.append((item, px))
                        modes.add(mode)
                        terms += 1
                        it = (0, k, MODE[mode], int(k == 0), 0)
                        item = None
                    if b.rng.random() < 0.2:
                        b.drive(it=it)
                        continue
                    b.drive(ar=(int(addr is None), addr), it=it)
                    item = nxt
                    break
            for _ in range(5):
                await b.sample()
                compare()
                b.drive()
            assert not want
    assert len(modes) == 7
    dut._log.info(f"{terms} terms compared with the image")
    await b.finish()


# ---------------------------------------------------------------- layers
class Case:
    """one layer with random data and the results of the direct convolution"""

    def __init__(self, l, rng, add=False, pad=None):
        self.l, self.wt = l, Weights(l, rng)
        self.pad = int(rng.integers(-128, 128)) if pad is None else pad
        self.x = rng.integers(-128, 128, (l.cin, l.h, l.w))
        self.old = rng.integers(-128, 128, (l.cout, l.ho, l.wo)) if add else None
        self.ref = reference(l, self.wt, self.x, self.pad, LO, self.old)
        self.slices = [words(self.wt.slice(l, g)) for g in range(l.ch_groups)]

    async def load_maps(self, b, rbase, wbase):
        await b.dma(dma_writes(0, rbase, map_words(self.x)))
        if self.old is not None:
            await b.dma(dma_writes(0, wbase, map_words(self.old)))

    async def read_back(self, b, wbase):
        l = self.l
        wd = -(-l.wo // 8)
        got = await b.dma(dma_reads(0, wbase, l.cout * l.ho * wd))
        got = np.array(got, "<u8").view(np.int8).reshape(l.cout, l.ho, wd * 8)[:, :, :l.wo]
        assert np.array_equal(got, self.ref), f"{l.name}: map in the SRAM is not the direct convolution"


class Slices:
    """Weight slices streamed through WB banks: slice s goes to bank s % WB as
    soon as slice s - WB is finished."""

    def __init__(self, npu):
        self.npu, self.n, self.end = npu, 0, {}
        self.s0 = 0

    def add(self, ws):
        s, npu = self.n, self.npu
        self.n += 1
        # the macro is read for the last time in cycle end; the model of the spec
        # writes 3 cycles later, which is a request on the port 2 cycles later
        npu.dma.add(("w", s), dma_writes(1, s % WB * BANK, ws),
                    lambda: s < WB or npu.b.cyc >= self.end.get(s - WB, 1 << 60) + 2)

    def args(self, s0):
        def end(g, t):
            self.end[s0 + g] = t
        return dict(slice_addr=lambda g: (s0 + g) % WB * BANK,
                    slice_ready=lambda g: ("w", s0 + g) in self.npu.dma.done, slice_end=end)


async def run_case(npu, c, rbase, wbase, **kw):
    """load the slices while the layer runs"""
    sl = Slices(npu)
    npu.dma = Dma(npu.b, npu.dma.gap)
    for ws in c.slices:
        sl.add(ws)
    return await npu.layer(c.l, rbase, wbase, c.old is not None, c.ref, c.pad, LO, **sl.args(0), **kw)


def break_testbench(npu):
    maps = dict(MAP)
    if BREAK == "item_late":
        npu.item_delay = 2
    elif BREAK == "shortcut_late":
        npu.sr_lead = 4
    elif BREAK == "pool_on_next_image":
        maps.update(v=2048, out=4080)
    elif BREAK == "output_in_input_bank":
        maps["y2"] = 1024
    else:
        assert not BREAK
    return maps


@test("b04", skip=WB != 2)
async def b04_single_layers(dut):
    b = Bench(dut, seed=4)
    await b.start()
    rng = np.random.default_rng(4)
    npu = Npu(b)
    maps = break_testbench(npu)
    for name in LAYERS or NET:
        src, dst, add = FLOW[name]
        c = Case(NET[name], rng, add)
        await c.load_maps(b, maps[src], maps[dst])
        b.new_junk = False
        cyc = await run_case(npu, c, maps[src], maps[dst])
        await c.read_back(b, maps[dst])
        dut._log.info(f"{name}: {cyc} cycles, all {c.ref.size} results right")
    await b.finish()


# ---------------------------------------------------------------- B5
@test("b05", skip=WB != 2)
async def b05_whole_network(dut):
    """Two images in a row, plus the first layer of a third one. The next image
    and all weights come in through the DMA port while the array works."""
    images = 2
    model = ct.Npu(dma_gap=DMA_GAP)        # cycles: calc/check_timing.py
    ends, bad, per = model.run(images=images)
    assert not bad and not model.errors
    b = Bench(dut, seed=5)
    await b.start()
    b.new_junk = False
    rng = np.random.default_rng(5)
    npu = Npu(b, gap=DMA_GAP)
    base = break_testbench(npu)
    net = list(NET.values())
    wts = {l.name: Weights(l, rng) for l in net}
    pads = {l.name: int(rng.integers(-20, 20)) for l in net}
    imgs = [rng.integers(-128, 128, (3, 32, 32)) for _ in range(images + 1)]
    slice_words = [words(wts[l.name].slice(l, g)) for l in net for g in range(l.ch_groups)]
    ns = len(slice_words)
    sl, y2_free = Slices(npu), [False]
    npu.dma.add(("a", 0), dma_writes(0, base["img"], map_words(imgs[0])))
    for n in range(images + 1):
        for s, ws in enumerate(slice_words):
            sl.add(ws)
            if s == IMG_AFTER_SLICE and n < images:
                npu.dma.add(("a", n + 1), dma_writes(0, base["img"], map_words(imgs[n + 1])), lambda: y2_free[0])
    await npu.tick()                       # the first DMA request is done one cycle later
    t0, got_ends, cycles, results = b.cyc + 1, [], [], []
    for n in range(images + 1):
        maps, s0 = {"img": imgs[n]}, n * ns
        y2_free[0] = False
        for l in net:
            if n == images and l.name != "conv1":
                break
            src, dst, add = FLOW[l.name]
            y2_free[0] = l.name.startswith("s3") or l.name == "fc"
            if l.name == "fc":
                maps["v"] = await pool(npu, base["x3"], base["v"], maps["x3"])
            ref = reference(l, wts[l.name], maps[src], pads[l.name], LO, maps[dst] if add else None)
            cyc = await npu.layer(l, base[src], base[dst], add, ref, pads[l.name], LO, **sl.args(s0),
                                  src_ready=lambda: src != "img" or ("a", n) in npu.dma.done)
            maps[dst] = ref
            if n < images:
                cycles.append((n, l.name, cyc))
            s0 += l.ch_groups
        if n < images:
            got_ends.append(b.cyc + 1 - t0)
            results.append(maps["out"].reshape(-1).tolist())
            dut._log.info(f"image {n}: result {results[-1]}")
    npu.dma.jobs.clear()
    for n, name, cyc in cycles:
        if n == images - 1:
            dut._log.info(f"{name}: {cyc} cycles, model {per[name]}")
            assert cyc == per[name], f"{name}: {cyc} cycles, model {per[name]}"
    assert got_ends == ends[:images], f"images end after {got_ends} cycles, model {ends[:images]}"
    dut._log.info(f"steady state: {got_ends[1] - got_ends[0]} cycles per image, model {ends[1] - ends[0]}")
    in_spec = {2: 201_314, 8: 210_225}               # numbers in the spec
    assert got_ends[1] - got_ends[0] == in_spec.get(DMA_GAP, ends[1] - ends[0])
    await b.idle(4)
    # the results of the last image leave through the DMA port
    out = np.array(await b.dma(dma_reads(0, base["out"], 10)), "<u8").view(np.int8)[::8]
    assert out.tolist() == results[-1]
    await b.finish()


async def pool(npu, src, dst, x3):
    """average pooling through pr / pw: 512 words read, 64 words written"""
    b = npu.b
    t0, total, n = b.cyc + 1, [0], [0]
    want = (x3.sum((1, 2)) + 32) >> 6
    writes = {}

    def side(t):
        if b.f & PR_RV:
            total[0] += int(np.frombuffer(b.pr_rdata.to_bytes(8, "little"), np.int8).sum())
            n[0] += 1
            if n[0] % 8 == 0:
                c = n[0] // 8 - 1
                v = (total[0] + 32) >> 6
                assert v == want[c], f"pooling channel {c}: {v}, expected {want[c]}"
                writes[t + npu.pp_lat] = (dst + c, b.rng.getrandbits(56) << 8 | v & 0xFF)
                total[0] = 0
        return (src + t - t0 if t - t0 < 512 else None), writes.pop(t, None)
    npu.side = side
    while n[0] < 512 or writes:
        await npu.tick()
    npu.side = None
    assert b.cyc + 1 - t0 == 519             # spec, "ResNet-8"
    return want.reshape(64, 1, 1)


# ---------------------------------------------------------------- B6, B7
def small(name="small", cin=3, cout=12, h=8, w=16, stride=1):
    return Layer(name, "conv", h, w, cin, 3, 3, stride, cout)


@test("b06")
async def b06_dma_during_work(dut):
    b = Bench(dut, seed=6)
    await b.start()
    rng = np.random.default_rng(6)
    # --- a request waits for its bank and is done exactly once ---
    for bank in range(4):
        a = bank * BANK + 200
        await b.dma(dma_writes(0, a, [unique(0, a + i) for i in range(30)]))
        for we in (0, 1):
            n = len(b.h_rx)
            await b.cycle(h=(we, 0, a + 25, unique(3, a)))
            for i in range(20):                              # bank busy: pr, ar, pw in turn
                kw = [dict(pr=a + i), dict(ar=(0, a + i)), dict(pw=(a + i, unique(4, i)))][i % 3]
                await b.cycle(**kw, h=(1, 0, a + 26, 0) if i % 4 == 0 else None)   # not taken: not ready
                assert not b.f & H_RDY
            await b.cycle()                                  # done here
            assert not b.f & H_RDY
            # another write to the same address right behind it: a second DMA write would destroy it
            await b.cycle(pw=(a + 25, unique(5, a + we)))
            assert b.f & H_RDY
            await b.idle(6)
            assert len(b.h_rx) == n + (1 - we)
            assert (await b.dma([(0, 0, a + 25, 0), (0, 0, a + 26, 0)])) == [unique(5, a + we), unique(0, a + 26)]
    for bank in range(WB):                                   # the same on the weight banks
        a = bank * BANK + 1000
        await b.dma(dma_writes(1, a, [unique(1, a + i) for i in range(10)]))
        await b.cycle(h=(0, 1, a + 9, 0))
        for i in range(9):
            await b.cycle(it=(1, a + i, 0, 0, 0))
            assert not b.f & H_RDY
        await b.idle(6)
        assert b.h_rx[-1] == unique(1, a + 9)
    # --- dense random DMA traffic during a layer: same results, same cycles ---
    npu = Npu(b)
    for case, (rbase, wbase) in enumerate([(100, 2 * BANK + 50), (3 * BANK, BANK)]):
        c = Case(small(cout=16), rng, add=True)
        nin, nout = c.x.size // 8, c.ref.size // 8
        k9 = c.l.k + PAR_WORDS
        cycles = []
        for traffic in (False, True):
            npu.dma = Dma(b)
            await c.load_maps(b, rbase, wbase)
            for g, ws in enumerate(c.slices):
                await b.dma(dma_writes(1, g * BANK, ws))
            free = [a for a in range(4 * BANK) if not rbase <= a < rbase + nin and not wbase <= a < wbase + nout]
            banks = (rbase // BANK, wbase // BANK)
            free = [a for a in free if a // BANK in banks]   # only the banks the layer works on
            reqs = []
            for _ in range(4000):
                sel, we = b.rng.random() < 0.3, b.rng.random() < 0.5
                if we:
                    a = b.rng.randrange(WB) * BANK + b.rng.randrange(k9, BANK) if sel else b.rng.choice(free)
                else:
                    a = b.rng.randrange(WB * BANK) if sel else b.rng.choice(banks) * BANK + b.rng.randrange(BANK)
                reqs.append((int(we), int(sel), a, b.rng.getrandbits(64)))
            if traffic:
                npu.dma.add("traffic", reqs)
            n, waits, reads = len(b.h_rx), b.m.waits, b.m.dma_reads
            cycles.append(await npu.layer(c.l, rbase, wbase, True, c.ref, c.pad, LO,
                                          slice_addr=lambda g: g * BANK))
            await npu.drain_dma()
            await b.idle(6)
            assert len(b.h_rx) - n == (sum(not q[0] for q in reqs) if traffic else 0) == b.m.dma_reads - reads
            if traffic:
                dut._log.info(f"case {case}: 4000 DMA requests, {b.m.waits - waits} cycles of waiting")
                assert b.m.waits - waits > 300
            await c.read_back(b, wbase)
        assert cycles[0] == cycles[1], f"the DMA changes the cycles: {cycles}"
    await b.finish()


@test("b07")
async def b07_reset_while_running(dut):
    b = Bench(dut, seed=7)
    await b.start()
    rng = np.random.default_rng(7)
    npu = Npu(b)
    c = Case(small(cout=16, h=4), rng)
    rbase, wbase = BANK + 11, 3 * BANK + 400
    await c.load_maps(b, rbase, wbase)
    for g, ws in enumerate(c.slices):
        await b.dma(dma_writes(1, g * BANK, ws))
    total = await npu.layer(c.l, rbase, wbase, False, c.ref, c.pad, LO, slice_addr=lambda g: g * BANK)
    await c.read_back(b, wbase)
    for i in range(12):
        # stop at any point, DMA requests waiting or running, then reset; the
        # requests of the reset cycles are random and must not do anything
        npu.dma = Dma(b)
        reqs = [(0, b.rng.getrandbits(1), b.rng.randrange(2 * BANK), 0) for _ in range(total)]
        npu.dma.add("traffic", reqs)
        stop = b.rng.randrange(3, total - 1)
        assert await npu.layer(c.l, rbase, wbase, False, c.ref, c.pad, LO,
                               slice_addr=lambda g: g * BANK, stop_at=stop) is None
        npu.ctrl = None
        await b.reset(1 + i % 3)
        if i % 2:                                # nothing may come out of the pipelines
            for _ in range(30):
                await b.cycle()
                assert b.f == H_RDY, f"output {b.f:08b} after a reset"
        # input map and weights are still in the SRAM: a reset does not clear it
        npu.dma = Dma(b)
        n = await npu.layer(c.l, rbase, wbase, False, c.ref, c.pad, LO, slice_addr=lambda g: g * BANK)
        assert n == total
        if i % 4 == 0:
            await c.read_back(b, wbase)
    await b.finish()


# ---------------------------------------------------------------- B8
@test("b08")
async def b08_broken_rule_is_reported(dut):
    b = Bench(dut, seed=8)
    await b.start()
    await b.dma([(1, 0, bank * BANK + i, unique(0, i)) for bank in range(4) for i in range(8)])
    n = 0
    for x in range(4):
        a, other = x * BANK, (x + 1) % 4 * BANK
        third = (x + 2) % 4 * BANK
        # allowed: no failure
        for kw in (dict(ar=(0, a), pr=other, pw=(third, 7)), dict(ar=(1, a), pr=a), dict(ar=(1, a), pw=(a + 9, 7)),
                   dict(ar=(0, a)), dict(pr=a), dict(pw=(a + 9, 7))):
            await b.cycle(**kw, h=(0, 0, a + 1, 0) if b.m.hold is None else None)   # the DMA port waits by itself
            await b.idle(2)
            assert b.sva_errors() == (n, 0, 0), f"{kw}: reported although it is allowed"
        # not allowed: exactly one failure each
        for kw in (dict(ar=(0, a), pr=a + 1), dict(ar=(0, a), pw=(a + 9, 7)), dict(pr=a, pw=(a + 9, 7)),
                   dict(ar=(0, a), pr=a + 1, pw=(a + 9, 7)), dict(ar=(0, a), pr=a)):
            await b.cycle(**kw)
            n += 1
            await b.idle(2)
            assert b.sva_errors() == (n, 0, 0), f"bank {x}, {sorted(kw)}: not reported"
    await b.finish(sva=(n, 0, 0))


# ---------------------------------------------------------------- B9
def random_layer(rng):
    kind = rng.choice(["s1", "s1", "s2", "s2", "1x1", "fc"])
    cout = int(rng.integers(1, 21))
    while True:
        if kind == "fc":
            return Layer("fc", "fc", 1, 1, int(rng.choice([1, 2, 22, 64, 200, 1000, 1015])), 1, 1, 1, cout)
        cin, h, w = int(rng.integers(1, 13)), int(rng.integers(1, 9)), int(rng.choice([8, 16, 24, 32]))
        if kind == "s1":
            l = Layer("3x3 s1", "conv", h, w, cin, 3, 3, 1, cout)
        else:
            k = 3 if kind == "s2" else 1
            l = Layer(f"{k}x{k} s2", "conv", 2 * ((h + 1) // 2), 16 * ((w + 8) // 16), cin, k, k, 2, cout)
        if l.blocks * max(l.k, 22) * l.reads // l.k < 7000:
            return l


@test("b09")
async def b09_random_layers(dut):
    """random layers, padding, DMA rate, pauses, places in the SRAM"""
    b = Bench(dut, seed=900 + SEED)
    await b.start()
    rng = np.random.default_rng(900 + SEED)
    for i in range(COUNT):
        l = random_layer(rng)
        add = bool(rng.integers(2)) and l.kind != "fc"
        c = Case(l, rng, add)
        nin, nout = len(map_words(c.x)), len(map_words(c.ref))
        banks = rng.permutation(4)
        rbase, wbase = (int(banks[j]) * BANK + int(rng.integers(0, BANK - n + 1)) for j, n in ((0, nin), (1, nout)))
        lo, hi = [(2, 2), (2, 5), (1, 20), (8, 8)][rng.integers(4)]
        npu = Npu(b, gap=lambda: b.rng.randint(lo, hi), pp_lat=int(rng.integers(1, 9)))
        p = float(rng.choice([0, 0, 0.05, 0.5]))
        npu.stall = lambda: b.rng.random() < p
        await c.load_maps(b, rbase, wbase)
        cyc = await run_case(npu, c, rbase, wbase)
        await npu.drain_dma()
        await c.read_back(b, wbase)
        dut._log.info(f"{i}: {l.name} {l.cin}x{l.h}x{l.w} -> {l.cout}, shortcut {add}, pad {c.pad}, "
                      f"DMA every {lo}-{hi}, pauses {p}: {cyc} cycles")
    await b.finish()


@test("b09")
async def b09_random_ports(dut):
    """all ports at random, only rule 1 is kept, now and then a reset"""
    b = Bench(dut, seed=950 + SEED)
    await b.start()
    r = b.rng
    for i in range(400 * COUNT):
        if i % 500 == 0:
            load = r.choice([0.1, 0.5, 0.95])
            span = r.choice([2, 40, BANK])           # few addresses: writes and reads meet
        await b.sample()
        banks = r.sample(range(4), 3)
        a = [x * BANK + r.randrange(span) for x in banks]
        on = [r.random() < load for _ in range(5)]
        b.pad = r.getrandbits(8)
        # the requests of a reset cycle must be ignored
        b.drive(rst_n=int(r.random() >= 0.003), ar=(int(r.random() < 0.2), a[0]) if on[0] else None,
                it=(int(r.random() < 0.2), r.randrange(WB) * BANK + r.randrange(span), r.randrange(7),
                    r.getrandbits(1), 0) if on[1] else None,
                pr=a[1] if on[2] else None,
                pw=(a[2], r.getrandbits(64)) if on[3] else None,
                h=(r.getrandbits(1), r.getrandbits(1), r.randrange(WB if WB < 4 else 4) * BANK + r.randrange(span),
                   r.getrandbits(64)) if on[4] else None)
    await b.finish()


# ---------------------------------------------------------------- B10
@test("b10", skip=WB != 10)
async def b10_all_weights_on_chip(dut):
    b = Bench(dut, seed=10)
    await b.start()
    rng = np.random.default_rng(10)
    npu = Npu(b)
    addr, cases, start = 0, {}, {}
    for name, l in NET.items():                    # one slice behind the other
        c = cases[name] = Case(l, rng, FLOW[name][2])
        start[name] = []
        for ws in c.slices:
            start[name].append(addr)
            await b.dma(dma_writes(1, addr, ws))
            addr += len(ws)
    dut._log.info(f"all weights and parameters: {addr} words")
    assert 9 * BANK < addr <= 10 * BANK
    b.new_junk = False
    for name in LAYERS or NET:
        c, (src, dst, _) = cases[name], FLOW[name]
        await c.load_maps(b, MAP[src], MAP[dst])
        cyc = await npu.layer(c.l, MAP[src], MAP[dst], c.old is not None, c.ref, c.pad, LO,
                              slice_addr=start[name].__getitem__)
        await c.read_back(b, MAP[dst])
        dut._log.info(f"{name}: {cyc} cycles, all {c.ref.size} results right")
    await b.finish()
