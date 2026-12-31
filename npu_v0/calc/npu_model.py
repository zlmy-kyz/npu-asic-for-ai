"""Cycle model of the spec draft: controller, post-processing and DMA around the
buffer (spec v0.3) and the array (array_v0).

"Cycle t" of a request is the cycle in which it is on the port of the buffer.
Weights, parameters, layer settings, images and results only move through the
modelled external memory and SRAMs. A wrong address, a late parameter, a bank
used twice, a weight bank overwritten too early give an error or a wrong result.
The controller only gets the 4 setting words of a layer and only adds; the
post-processing uses the formulas of the hardware. The expected values come from
tflite_ref.py, which knows nothing about all this.
"""
import sys
from collections import deque
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "buffer_v0" / "calc"))
import tflite_ref as ref                                       # noqa: E402
from check_timing import ALIGN, BANK, FLOW, MAP                # noqa: E402
from model import GAP, N, Layer, resnet8                       # noqa: E402

LANES = 4                   # columns of the post-processing
RD = 3                      # request to output, all read ports of the buffer
CFGW, PARW = 4, 9           # setting words in front of the first slice of a layer, parameter words
K33S1, K33S2, K11S1, K11S2, POOL = range(5)
MODES = {K33S1: ("s1_l", "s1_c", "s1_r"), K33S2: ("s2_0", "s2_1", "s2_2"), K11S1: ("one",), K11S2: ("s2_0",)}
PIX = {m: np.arange(8) * s + o for m, (o, s) in ALIGN.items()}
MAGIC = 0xA5
FIELDS = [                  # word, lowest bit, bits: the layer settings
    ("kind", 0, 0, 3), ("add", 0, 3, 1), ("old_big", 0, 4, 1), ("img_free", 0, 5, 1), ("last", 0, 6, 1),
    ("h", 0, 8, 8), ("wd", 0, 16, 6), ("cin", 0, 22, 10), ("k", 0, 32, 10), ("slices", 0, 42, 7),
    ("s_in", 0, 49, 5), ("s_sum", 0, 54, 5),
    ("ch_step", 1, 0, 12), ("out_step", 1, 12, 12), ("rbase", 1, 24, 12), ("wbase", 1, 36, 12), ("pad", 1, 48, 8),
    ("zp_out", 2, 0, 8), ("lo", 2, 8, 8), ("hi", 2, 16, 8), ("zp_old", 2, 24, 8), ("zp_sum", 2, 32, 8),
    ("sum_lo", 2, 40, 8), ("sum_hi", 2, 48, 8),
    ("m_in", 3, 0, 32), ("m_sum", 3, 32, 32)]
SIGNED = {"pad", "zp_out", "lo", "hi", "zp_old", "zp_sum", "sum_lo", "sum_hi"}


def pack(c):
    w = [0] * CFGW
    for name, i, lsb, bits in FIELDS:
        v = int(c.get(name, 0))
        assert (-(1 << bits - 1) <= v < 1 << bits - 1) if name in SIGNED else 0 <= v < 1 << bits, (name, v)
        w[i] |= (v & (1 << bits) - 1) << lsb
    return np.array(w, "<u8").view(np.uint8).reshape(CFGW, N)


def unpack(rows):
    w = [int(x) for x in np.ascontiguousarray(rows).reshape(-1).view("<u8")]
    c = {}
    for name, i, lsb, bits in FIELDS:
        v = w[i] >> lsb & (1 << bits) - 1
        c[name] = v - (1 << bits) if name in SIGNED and v >> bits - 1 else v
    return c


# ------------------------------------------------------------------ arithmetic of the hardware
def hw_shift(hi, e):
    return (hi + (1 << e >> 1) - ((hi < 0) & (e > 0))) >> e


def hw_mbqm(x, m, e):
    return hw_shift((x * m + (1 << 30)) >> 31, e)


# ------------------------------------------------------------------ offline tool
class QLayer:
    """One layer with quantization, as the offline tool would write it."""

    def __init__(self, l, src, dst, add, kind, rng, relu):
        self.l, self.src, self.dst, self.is_add, self.kind, self.relu = l, src, dst, add, kind, relu
        self.rng = rng

    def quantize(self, x, s_x, zp_x, old=None):
        """Choose weights and scales so that the results use the 8-bit range;
        returns the results with their scale and zero point."""
        l, rng = self.l, self.rng
        if self.kind == POOL:
            self.zp_in = zp_x
            return ref.average_pool(x).reshape(-1, 1, 1), s_x, zp_x
        self.w = np.clip(np.rint(rng.normal(0, 45, (l.cout, l.cin, l.kh, l.kw))), -127, 127).astype(np.int64)
        s_w = rng.uniform(0.0005, 0.01, l.cout)
        self.zp_in = zp_x
        std = 45 * np.sqrt(l.k) * 60
        self.bias = np.rint(rng.normal(0, 0.3 * std, l.cout)).astype(np.int64)
        real = ref.conv(x, self.w, self.bias, zp_x, l.stride, [1 << 30] * l.cout, [1] * l.cout, 0,
                        -2**31, 2**31 - 1) * (s_w * s_x)[:, None, None]
        top, bot = np.quantile(real, 0.995), np.quantile(real, 0.005)
        self.zp_out = 0
        if self.relu and not self.is_add:
            s_y, self.zp_out = max(top, -bot, 1e-3) / 255, -128
        else:
            s_y = max(top - bot, abs(top), 1e-3) / 255
            self.zp_out = int(np.clip(np.rint(-128 - bot / s_y), -128, 127))
        self.lo = max(-128, self.zp_out) if self.relu else -128
        self.hi = 127
        ms = [ref.quantize_multiplier(float(s_x * a / s_y)) for a in s_w]
        self.mult, self.shift = [m for m, _ in ms], [s for _, s in ms]
        assert max(self.shift) <= 0
        if self.is_add:
            y = self.conv(x)
            o, s_o, zp_o = old
            s = (o - zp_o) * s_o + (y - self.zp_out) * s_y
            self.zp_old, self.zp_sum = zp_o, -128
            s_sum = max(np.quantile(np.abs(s), 0.995), 1e-3) / 255
            self.add_p = ref.add_params(s_o, s_y, s_sum)       # first input: the old data
            self.old_big = s_o >= s_y
            return self.expect(x, o), s_sum, self.zp_sum
        return self.expect(x), s_y, self.zp_out

    def conv(self, x):
        return ref.conv(x, self.w, self.bias, self.zp_in, self.l.stride, self.mult, self.shift,
                        self.zp_out, self.lo, self.hi)

    def expect(self, x, old=None):
        if self.kind == POOL:
            return ref.average_pool(x).reshape(-1, 1, 1)
        y = self.conv(x)
        return ref.add(old, y, self.zp_old, self.zp_out, self.add_p, self.zp_sum, -128, 127) if self.is_add else y

    def settings(self, rbase, wbase, img_free=False, last=False):
        l, pool = self.l, self.kind == POOL
        wd = max(1, -(-l.w // N))
        c = dict(kind=self.kind, add=self.is_add, img_free=img_free, last=last, h=l.h, wd=wd, cin=l.cin,
                 k=0 if pool else l.k, slices=1 if pool else l.ch_groups, ch_step=l.h * wd,
                 out_step=1 if pool else l.ho * -(-l.wo // N), rbase=rbase, wbase=wbase,
                 pad=0 if pool else self.zp_in, zp_out=0 if pool else self.zp_out,
                 lo=-128 if pool else self.lo, hi=127 if pool else self.hi)
        if self.is_add:
            small = self.add_p[1] if self.old_big else self.add_p[0]
            big = self.add_p[0] if self.old_big else self.add_p[1]
            assert big == (1 << 30, 0)          # always exactly 0.5, see add_params()
            c.update(old_big=self.old_big, zp_old=self.zp_old, zp_sum=self.zp_sum, sum_lo=-128, sum_hi=127,
                     m_in=small[0], s_in=-small[1], m_sum=self.add_p[2][0], s_sum=-self.add_p[2][1])
        return pack(c)

    def params(self, bias, mult, shift):
        p = np.zeros((PARW, N), np.uint8)
        p[0:4] = np.array(bias, "<i4").view(np.uint8).reshape(4, N)
        p[4:8] = np.array(mult, "<i4").view(np.uint8).reshape(4, N)
        p[8] = shift
        return p

    def payloads(self, cfg):
        """64-bit words of every slice, as [words][8] bytes"""
        l = self.l
        if self.kind == POOL:                   # 2 * sum * 2^30 >> 31, then >> log2(pixels)
            e = int(np.log2(l.h * l.w))
            assert 1 << e == l.h * l.w
            return [np.vstack([cfg, self.params([0] * N, [1 << 30] + [0] * 7, [e] + [0] * 7)])]
        out = []
        folded = self.bias - self.zp_in * self.w.sum((1, 2, 3))   # the array multiplies x, not x - zero point
        assert np.abs(folded).max() < 2**31
        for g in range(l.ch_groups):
            ws = np.zeros((l.k, N), np.int8)
            b, m, s = [0] * N, [0] * N, [0] * N
            for i, c in enumerate(range(g * N, min(g * N + N, l.cout))):
                ws[:, i] = self.w[c].reshape(-1)
                b[i], m[i], s[i] = folded[c], self.mult[c], -self.shift[c]
            out.append(np.vstack(([cfg] if g == 0 else []) + [ws.view(np.uint8), self.params(b, m, s)]))
        return out


def resnet8_q(rng):
    """ResNet-8 with random weights and matching scales; returns the layers in
    the order of the hardware (pooling included)."""
    kinds = {(3, 1): K33S1, (3, 2): K33S2, (1, 1): K11S1, (1, 2): K11S2}
    layers, tensors = [], {"img": (rng.integers(-128, 128, (3, 32, 32)), 1.0, -128)}
    relu = {"conv1", "s1_a", "s2_a", "s3_a"}
    for l in resnet8():
        if l.name == "fc":
            q = QLayer(Layer("pool", "pool", 8, 8, l.cin, 8, 8, 1, l.cin), "x3", "v", 0, POOL, rng, False)
            tensors["v"] = q.quantize(*tensors["x3"])
            layers.append(q)
        src, dst, add = FLOW[l.name]
        q = QLayer(l, src, dst, add, kinds[l.kw, l.stride], rng, l.name in relu)
        tensors[dst] = q.quantize(*tensors[src], tensors[dst] if add else None)
        layers.append(q)
    return layers


# ------------------------------------------------------------------ controller: order of the requests
def ar_gen(c):
    """(address or None = padding, item or None); item = (slice, k, mode, first, last of
    block, last of slice). Counters and additions only, all numbers are settings."""
    kind, wd, h = c["kind"], c["wd"], c["h"]
    two, three = kind in (K33S2, K11S2), kind in (K33S1, K33S2)
    ho, wdo = ((h + 1) >> 1, (wd + 1) >> 1) if two else (h, wd)
    rows, cnt = (3, 3) if three else (1, 2 if two else 1)
    top = left = int(kind == K33S1)
    dyw, dy = (2 * wd, 2) if two else (wd, 1)
    modes, held = MODES[kind], None
    for g in range(c["slices"]):
        blk, y0 = c["rbase"] - (wd if top else 0), -top
        for y in range(ho):
            col0 = -left
            for xg in range(wdo):
                k, ch = 0, blk
                for ci in range(c["cin"]):
                    row, yy = ch, y0
                    for _ in range(rows):
                        for i in range(cnt):
                            col = col0 + i
                            addr = row + col if 0 <= yy < h and 0 <= col < wd else None
                            end = ci == c["cin"] - 1 and yy == y0 + rows - 1 and i == cnt - 1
                            it = (g, k, modes[i if three else 0], k == 0, end, end and y == ho - 1 and xg == wdo - 1)
                            if three:           # needs the word to its right: one request later
                                yield addr, held
                                held = it
                                k += 1
                            else:
                                yield addr, it if i == cnt - 1 else None
                                k += i == cnt - 1
                        row, yy = row + wd, yy + 1
                    ch += c["ch_step"]
                col0 += dy
            blk, y0 = blk + dyw, y0 + dy
    if held:
        yield None, held


def out_addr_gen(c):
    """addresses of the result rows in the order the array delivers them (row 7 first)"""
    s = c["out_step"]
    start = c["wbase"]
    for g in range(c["slices"]):
        for n in range(s):
            for i in range(N):
                yield start + (7 - i) * s
            start += 1
        start += 7 * s


class Err(Exception):
    pass


class Sim:
    # A row goes through the lanes in 8 / LANES parts, one a cycle; s = cycle of its first part in
    # stage 0. That is the cycle on out_c, or later if the lanes are still busy with the rows before.
    # l1, l2: s to the write, without / with shortcut; pr_at: s to the shortcut read; sum: s to the
    # first use of the old word; x2: s to the second pass in stage 0; queue: rows that can wait;
    # par: last item of a slice to the first parameter word of the next; gap_add: least distance
    # of two last items in a layer with shortcut; cfg: cycles from the start of a layer to
    # the first request; load2use: last weight word written to the first request that needs the
    # slice; free2load: last item of a slice to the first DMA write done in its bank (the
    # request is one cycle earlier);
    # next: last write of a layer to the start of the next one.
    T = dict(l1=8, l2=24, pr_at=8, sum=12, x2=16, queue=4, par=33, gap_add=32, cfg=8, load2use=4, free2load=4, next=2)

    def __init__(self, layers, wb=2, gap=2, burst=16, lat=0, maps=MAP, bug=None, resident=False, img_at="s3_a", **kw):
        self.T = {**Sim.T, **kw}
        self.layers, self.wb, self.gap, self.burst, self.lat = layers, wb, gap, burst, lat
        self.maps, self.bug, self.resident = maps, bug, resident
        self.t = 0
        self.act = np.zeros((4 * BANK, N), np.int64)
        self.wmem = np.zeros((wb * BANK, N), np.uint8)
        self.win = np.zeros(4 * N, np.int64)
        self.used, self.ev, self.par_ev = {}, {}, {}
        # external memory: the weight stream (header word + payload per slice)
        self.slices, self.first = [], []
        for n, q in enumerate(layers):
            cfg = q.settings(maps[q.src], maps[q.dst], q.l.name == img_at, n == len(layers) - 1)
            self.first.append(len(self.slices))
            self.slices += q.payloads(cfg)
        self.stream_words = sum(len(p) + 1 for p in self.slices)
        self.base = []                          # word address of every slice, if all are resident
        a = 0
        for p in self.slices:
            assert len(p) <= BANK
            self.base.append(a)
            a += len(p)
        self.payload_words = a
        if resident:
            assert a <= wb * BANK
            self.wmem[:a] = np.vstack(self.slices)
        # DMA
        self.dma_on = True
        self.sl_n = 0                           # next slice to load (counts over all images)
        self.words, self.pos, self.job, self.h_t = None, 0, None, 0
        self.ext_n = 0
        self.h_first = None                     # cycle in which the waiting word could be done for the first time
        self.loaded = {}                        # slice -> first cycle the controller may use it
        self.freed = {}                         # slice -> first cycle of a DMA write in its bank
        self.images, self.img_free_at, self.img_full_at = deque(), 0, None
        self.results, self.res_jobs = [], deque()
        self.mul = {}                           # cycle -> user of the multiplier
        self.par = [None] * PARW                # parameter registers: raw words
        self.par_slice = [None] * PARW
        self.log = {}
        self.stat = dict(wait_slice=0, wait_param=0, wait_gap=0, wait_img=0, queue=0)
        self.free, self.queue, self.half = 0, [], []         # lanes: next free cycle; waiting rows; parts of a word

    # ---- helpers
    trace = None            # a list: every request is noted as (cycle on the port, port, details)

    def note(self, t, port, *what):
        if self.trace is not None:
            self.trace.append((t, port, *what))

    def claim(self, bank, who):
        u = self.used.setdefault(self.t, {})
        if bank in u:
            raise Err(f"cycle {self.t}: {who} and {u[bank]} on bank {bank}")
        u[bank] = who

    def at(self, t, *e):
        self.ev.setdefault(t, []).append(e)

    def slice_addr(self, s):
        return self.base[s % len(self.slices)] if self.resident else s % self.wb * BANK

    def ready(self, s):
        return self.resident or self.t >= self.loaded.get(s, 1 << 60)

    # ---- post-processing: x = out_c + bias in S1, product S2-S3, rounding S4, shift S5, zero point S6
    def use_mul(self, t, who):
        if t in self.mul:
            raise Err(f"cycle {t}: multiplier used by {who} and {self.mul[t]}")
        self.mul[t] = who

    def parword(self, first, n, i, s):
        for w in range(first, first + n):
            if self.par_slice[w] != s:
                raise Err(f"cycle {self.t}: row of slice {s} uses a parameter of slice {self.par_slice[w]}")
        raw = np.concatenate(self.par[first:first + n])
        return int(raw.view("<i4")[i]) if n == 4 else int(raw[i])

    def collect(self, t, y):
        """the parts of a word are written together"""
        self.half.append(y)
        if len(self.half) == N // LANES:
            self.at(t, "pw", np.concatenate(self.half))
            self.half = []

    def pp_events(self):
        for w, v, s in self.par_ev.pop(self.t, []):
            self.par[w], self.par_slice[w] = v, s
        t, c = self.t, self.c
        parts = N // LANES
        # reads come before the write of the same cycle: a write is seen one cycle later
        todo = sorted(self.ev.pop(t, []), key=lambda e: e[0] == "pw")
        for e in todo:                          # a row can add its first part
            op = e[0]
            if op == "row":
                _, i, s, acc = e
                s0 = max(t, self.free)
                self.free = s0 + parts
                self.queue = [x for x in self.queue + [s0 + parts - 1] if x > t]   # last cycle in the queue
                self.stat["queue"] = max(self.stat["queue"], len(self.queue))
                if len(self.queue) > self.T["queue"]:
                    raise Err(f"cycle {t}: {len(self.queue)} rows are waiting for the lanes")
                for n in range(parts):
                    x = "part", i, s, n, acc[n * LANES:(n + 1) * LANES]
                    if s0 + n == t:
                        todo.append(x)
                    else:
                        self.at(s0 + n, *x)
                if c["add"]:
                    self.at(s0 + self.T["pr_at"], "pr", next(self.pr_addr))
            elif op == "part":
                _, i, s, n, acc = e
                x = acc + self.parword(0, 4, i, s)
                if np.abs(x).max() >= 2**31:
                    raise Err("S1 overflow")
                self.use_mul(t + 2, "conv")           # stage 0 chooses, 1 adds the bias
                self.at(t + 2, "mult", i, s, n, x)
            elif op == "mult":
                self.at(t + 3, "shift", *e[1:4], (e[4] * self.parword(4, 4, e[1], e[2]) + (1 << 30)) >> 31)
            elif op == "shift":                 # 5 after stage 0: shift register is read
                y = np.clip(hw_shift(e[4], self.parword(8, 1, e[1], e[2])) + c["zp_out"], c["lo"], c["hi"])
                if c["add"]:
                    self.at(t - 5 + self.T["sum"], "sum", e[3], y)
                else:
                    self.collect(t - 5 - e[3] + self.T["l1"], y)
            elif op == "pr":
                self.claim(e[1] // BANK, "shortcut read")
                self.note(t, "pr", e[1], True)
                self.old.append((t + RD, self.act[e[1]].copy()))
            elif op == "sum":                   # y and the old word are both in registers now
                n = e[1]
                due, old = self.old[0] if self.old else (None, None)
                # kept in a register until the next word is there
                if due is None or not due + 1 <= t <= due + parts:
                    raise Err(f"cycle {t}: old word arrives in cycle {due}")
                if n == parts - 1:
                    self.old.popleft()
                y, o = e[2] - c["zp_out"], old[n * LANES:(n + 1) * LANES] - c["zp_old"]
                big, small = (o, y) if c["old_big"] else (y, o)
                x = (big << 19) + hw_shift((small * c["m_in"] + (1 << 10)) >> 11, c["s_in"])
                s1 = t - self.T["sum"]          # this part in stage 0, first pass
                self.use_mul(s1 + self.T["x2"] + 2, "sum")
                v = np.clip(hw_mbqm(x, c["m_sum"], c["s_sum"]) + c["zp_sum"], c["sum_lo"], c["sum_hi"])
                self.collect(s1 - n + self.T["l2"], v)
            elif op == "pool":
                self.claim(e[1] // BANK, "pool read")
                self.note(t, "pr", e[1], False)
                self.pool_sum += int(self.act[e[1]].sum())
                if e[2]:
                    self.at(t + 5, "row", 0, e[3], np.array([2 * self.pool_sum] + [0] * 7))
                    self.pool_sum = 0
            elif op == "pw":
                a = next(self.pw_addr)
                self.claim(a // BANK, "result write")
                self.note(t, "pw", a, e[1])
                self.act[a] = e[1]
                self.to_write -= 1
                self.last_pw = t

    # ---- DMA: one 64-bit word every `gap` cycles, `lat` more in front of every burst
    def dma(self):
        t = self.t
        if self.job is None:
            if self.res_jobs and t >= self.res_jobs[0][0]:
                self.job, self.words, self.pos = "res", self.res_jobs.popleft()[1:], 0
            elif self.images and self.img_full_at is None and t >= self.img_free_at:
                self.job, self.words, self.pos = "img", self.images.popleft().reshape(-1, N), 0
                self.img_free_at = 1 << 60
                self.h_t = max(self.h_t, t + self.lat)
            elif not self.resident and self.sl_n < self.sl_end:
                s = self.sl_n
                if s >= self.wb and t < self.freed.get(s - self.wb, 1 << 60):
                    return
                self.job, self.words, self.pos = "w", self.slices[s % len(self.slices)], 0
                # the header word; a slow memory needs its usual time for it
                self.h_t = max(self.h_t, t + (self.gap if self.gap > 2 else 1) + self.lat)
                self.ext_n += 1
        if self.job is None or t < self.h_t:
            return
        # the request was taken in an earlier cycle, this is the cycle in which it is done
        if self.h_first is None:
            self.h_first = t
        if self.job == "w":
            a = self.sl_n % self.wb * BANK + self.pos
            if a // BANK == self.it_bank:
                raise Err(f"cycle {t}: DMA and array on weight bank {a // BANK}")
            self.wmem[a] = self.words[self.pos]
            self.note(self.h_first - 1, "h", 1, 1, a, self.words[self.pos], t)
        else:
            a = self.maps["img"] + self.pos if self.job == "img" else self.words[0] + self.pos
            if a // BANK in self.used.get(t, {}):
                return                                  # bank busy, wait
            if self.job == "img":
                self.act[a] = self.words[self.pos]
                self.note(self.h_first - 1, "h", 1, 0, a, self.act[a].copy(), t)
            else:
                self.note(self.h_first - 1, "h", 0, 0, a, self.act[a].copy(), t)
                self.results[-1][1].append(int(self.act[a][0]))
        self.h_first = None
        self.pos += 1
        self.ext_n += 1
        if self.bug == "use_early" and self.job == "w" and self.pos == 1:
            self.loaded[self.sl_n] = t + self.T["load2use"]
        self.h_t = t + self.gap + (self.lat if self.ext_n % self.burst == 0 else 0)
        n = self.words[1] if self.job == "res" else len(self.words)
        if self.pos == n:
            if self.job == "w":
                if self.bug != "use_early":
                    self.loaded[self.sl_n] = t + self.T["load2use"]
                    self.note(t + self.T["load2use"] - 2, "wt_loaded")
                self.sl_n += 1
            elif self.job == "img":
                self.img_full_at = t + self.T["load2use"]
                self.note(t + self.T["load2use"] - 2, "img_loaded")
            else:
                self.results[-1][0] = t + RD + 2
            self.job = None

    # ---- one layer
    def layer(self, q, s0, wait_img=False):
        T, wbank = self.T, BANK
        while not self.ready(s0):                       # the settings are in front of the first slice
            self.stat["wait_slice"] += 1
            self.tick()
        t0, a0 = self.t, self.slice_addr(s0)
        self.c = c = unpack(self.wmem[a0:a0 + CFGW])
        self.cfg_reads = {t0 + i for i in range(CFGW)}
        for i in range(CFGW):
            self.note(t0 + i, "it", 2, a0 + i, self.wmem[a0 + i].copy())
        self.note(t0 + CFGW + RD, "cfg", c)     # the registers hold all 4 words
        if c["img_free"]:
            self.img_free_at = t0 + T["cfg"]
            self.note(t0 + T["cfg"] - 3, "img_free")
        self.pr_addr, self.pw_addr = out_addr_gen(c), out_addr_gen(c)
        self.old, self.pool_sum = deque(), 0
        run = t0 + T["cfg"]
        pool = c["kind"] == POOL
        self.to_write = c["cin"] if pool else c["slices"] * c["out_step"] * N
        reqs = iter(()) if pool else ar_gen(c)
        nxt = next(reqs, None)
        pool_n, pool_w = 0, 0
        if pool:
            self.pw_addr = iter(range(c["wbase"], c["wbase"] + c["cin"]))
        gap = T["gap_add"] if c["add"] else GAP
        item, last_u = None, -gap
        par_g, par_i, par_from = 0, 0, run
        A, B = [], []
        while nxt or item or self.to_write or par_i < PARW:
            t = self.t
            self.it_bank = a0 // wbank if t in self.cfg_reads else -1
            # --- weight port: an item, else a parameter word
            if item:
                g, k, mode, first, last, end = item
                a = self.slice_addr(s0 + g) + (CFGW if g == 0 else 0) + k
                self.it_bank = a // wbank
                self.note(t, "it", 0, a, mode, first, last)
                if first:
                    A, B = [], []
                A.append(self.wmem[a].view(np.int8).astype(np.int64))
                B.append(self.win[PIX[mode]])
                if last:
                    if t - last_u < GAP:
                        raise Err(f"cycle {t}: in_last only {t - last_u} cycles after the previous one")
                    if len(A) != c["k"]:
                        raise Err(f"block has {len(A)} items")
                    last_u = t
                    if self.bug == "free_early":        # given back after the first block
                        self.freed.setdefault(s0 + g, t + T["free2load"])
                    out = np.array(A).T @ np.array(B)
                    for r in range(N):                  # in_last on the array port in t + 3, rows from + 18
                        self.at(t + RD + 2 * N + 2 + r, "row", 7 - r, s0 + g, out[7 - r])
                    if end:
                        if par_g != g or par_i < PARW:
                            raise Err(f"cycle {t}: slice {g} ends before its parameters are read")
                        self.freed[s0 + g] = t + T["free2load"]
                        self.note(t + 1, "wt_free")
                        if g + 1 < c["slices"]:
                            par_g, par_i, par_from = g + 1, 0, t + T["par"]
                item = None
            elif par_i < PARW and t >= par_from and self.ready(s0 + par_g):
                a = self.slice_addr(s0 + par_g) + (CFGW if par_g == 0 else 0) + c["k"] + par_i
                self.it_bank = a // wbank
                self.note(t, "it", 1, a)
                self.par_ev.setdefault(t + RD + 1, []).append((par_i, self.wmem[a].copy(), s0 + par_g))
                par_i += 1
                if pool and par_i == PARW:
                    self.freed[s0] = t + T["free2load"]
                    self.note(t + 1, "wt_free")
            # --- activation port
            if nxt and t >= run:
                addr, it = nxt
                go = True
                if wait_img and (self.img_full_at is None or t < self.img_full_at):
                    go, why = False, "wait_img"
                elif it and not self.ready(s0 + it[0]):
                    go, why = False, "wait_slice"
                elif it and it[4] and self.bug != "no_gap" and t + 1 - last_u < gap:
                    go, why = False, "wait_gap"
                elif it and it[4] and self.bug != "no_param_wait" and (par_g != it[0] or par_i < PARW):
                    go, why = False, "wait_param"
                if go:
                    self.note(t, "ar", addr, c["pad"])
                    if addr is None:
                        w = np.full(N, c["pad"])
                    else:
                        self.claim(addr // BANK, "array read")
                        w = self.act[addr]
                    self.win = np.concatenate((self.win[N:], w))
                    item = it
                    nxt = next(reqs, None)
                else:
                    self.stat[why] += 1
            if pool and t >= run and pool_n < c["cin"] * c["ch_step"]:
                pool_w = pool_w + 1 if pool_w < c["ch_step"] else 1
                self.at(t, "pool", c["rbase"] + pool_n, pool_w == c["ch_step"], s0)
                pool_n += 1
            self.pp_events()
            self.finish_tick()
        if wait_img:
            self.img_full_at = None
        end = self.last_pw
        self.note(end, "layer_end")
        if c["last"]:
            self.note(end + 1, "net_done")
        while self.t < end + T["next"]:
            self.tick()
        return end + T["next"] - t0

    it_bank = -1

    def finish_tick(self):
        self.dma()
        self.used.pop(self.t, None)
        self.mul.pop(self.t, None)
        self.it_bank = -1
        self.t += 1

    def tick(self):
        self.finish_tick()

    # ---- programs
    def read_map(self, base, shape):
        c, h, w = shape
        wd = -(-w // N)
        return self.act[base:base + c * h * wd].reshape(c, h, wd * N)[:, :, :w].copy()

    def run_images(self, images, check=None):
        """returns (cycle in which the result is in external memory, per image)"""
        self.sl_end = (len(images) + 1) * len(self.slices)
        self.images.extend(images + [images[0]])        # one more, so that the last image also shares the DMA
        ends, self.per = [], {}
        check = check or [expected(self.layers, x) for x in images]
        for n in range(len(images)):
            for i, q in enumerate(self.layers):
                t0 = self.t
                self.layer(q, n * len(self.slices) + self.first[i], wait_img=q.src == "img")
                self.per[q.l.name] = self.t - t0
                want = check[n][i]
                got = self.read_map(self.maps[q.dst], want.shape)
                if not np.array_equal(got, want):
                    bad = got != want
                    raise Err(f"image {n}, {q.l.name}: {bad.sum()} of {bad.size} results wrong")
            self.results.append([None, []])
            self.res_jobs.append((self.t, self.maps[q.dst], q.l.cout))
            ends.append(self.t)
        while self.results[-1][0] is None:
            self.tick()
        for n, (_, r) in enumerate(self.results):
            if r != check[n][-1].reshape(-1).tolist():
                raise Err(f"image {n}: result in external memory is wrong")
        return ends


def expected(layers, img):
    t, out = {"img": img}, []
    for q in layers:
        t[q.dst] = q.expect(t[q.src], t.get(q.dst))
        out.append(t[q.dst])
    return out
