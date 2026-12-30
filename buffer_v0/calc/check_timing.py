"""Cycle-by-cycle model of the buffer spec, running a whole ResNet-8 image.

It plays every part of the NPU: host port (DMA), buffer, controller, array
(function and timing of array_v0) and a simplified post-processing. Data goes
through the modelled SRAMs only, so a wrong address, a wrong cycle, a bank used
twice in one cycle or a map overwritten too early gives a wrong result or an
error. The reference is a direct computation that does not use the tiling.

Usage: python check_timing.py            whole network + broken variants
"""
import sys
import time
import numpy as np
from model import GAP, N, pad_left, resnet8

RD_LAT = 3               # request to registered output, all read ports
BANK = 1024              # words per macro
PAR_WORDS = 9            # bias 4 + multiplier 4 + shift 1 words per slice
# base word address of every map in the 32 KB activation buffer
MAP = {"img": 2048, "x1": 0, "y1": 2048, "y2": 2048, "x2": 3072, "y3": 0, "x3": 1024,
       "v": 3072, "out": 3056}
# layer: (map read, map written, shortcut added)
FLOW = {"conv1": ("img", "x1", 0), "s1_a": ("x1", "y1", 0), "s1_b": ("y1", "x1", 1),
        "s2_a": ("x1", "y2", 0), "s2_1x1": ("x1", "x2", 0), "s2_b": ("y2", "x2", 1),
        "s3_a": ("x2", "y3", 0), "s3_1x1": ("x2", "x3", 0), "s3_b": ("y3", "x3", 1),
        "fc": ("v", "out", 0)}
# alignment: first pixel in the 4-word window (oldest word = pixels 0-7), pixel step
ALIGN = {"s1_l": (23, 1), "s1_c": (16, 1), "s1_r": (9, 1),
         "s2_0": (16, 2), "s2_1": (9, 2), "s2_2": (2, 2), "one": (24, 1)}
IMG_AFTER_SLICE = 36     # the next image is loaded after this weight slice


def requant(acc, bias, mult, shift, lo):
    v = (acc.astype(np.int64) + bias) * mult
    return np.clip((v + (1 << (shift - 1))) >> shift, lo, 127)


class Weights:
    """Random weights and requant parameters of one layer, packed per slice."""

    def __init__(self, l, rng):
        self.w = rng.integers(-127, 128, (l.cout, l.k))
        self.bias = rng.integers(-2000, 2000, l.cout)
        self.shift = np.full(l.cout, 24)
        # scale to a useful output range
        self.mult = (rng.uniform(0.6, 1.4, l.cout) * 2**24 / (120 * np.sqrt(l.k))).astype(np.int64)

    def slice(self, l, g):
        """64-bit words of channel group g, as [words][8] bytes."""
        out = np.zeros((l.k + PAR_WORDS, N), np.uint8)
        ch = [c for c in range(g * N, g * N + N) if c < l.cout]
        for i, c in enumerate(ch):
            out[:l.k, i] = self.w[c].astype(np.int8).view(np.uint8)
        par = out[l.k:]
        b, m, s = (np.zeros(N, np.int32) for _ in range(3))
        for i, c in enumerate(ch):
            b[i], m[i], s[i] = self.bias[c], self.mult[c], self.shift[c]
        par[0:4] = b.view(np.uint8).reshape(4, N)
        par[4:8] = m.view(np.uint8).reshape(4, N)
        par[8] = s.astype(np.uint8)
        return out


def reference(l, wt, x, pad, lo, shortcut):
    """Direct convolution + requant + shortcut, no tiling."""
    pt, pl = pad_left(l.h, l.kh, l.stride), pad_left(l.w, l.kw, l.stride)
    big = np.full((l.cin, l.h + 2 * l.kh, l.w + 2 * l.kw), pad, np.int64)
    big[:, pt:pt + l.h, pl:pl + l.w] = x
    win = np.lib.stride_tricks.sliding_window_view(big, (l.kh, l.kw), axis=(1, 2))
    win = win[:, ::l.stride, ::l.stride][:, :l.ho, :l.wo]
    acc = np.einsum("chwyx,ocyx->ohw", win, wt.w.reshape(l.cout, l.cin, l.kh, l.kw))
    out = np.stack([requant(acc[c], wt.bias[c], wt.mult[c], wt.shift[c], lo) for c in range(l.cout)])
    return np.clip(out + shortcut, lo, 127) if shortcut is not None else out


def requests(l, base):
    """Activation word requests in order: (address or None = padding, item or None).

    The item is issued one cycle after its request: a 3x3 item one word late
    (it needs the word to its right), so one extra padding request ends a layer.
    """
    wd, one = max(1, l.w // N), l.kw == 1
    pt = pad_left(l.h, l.kh, l.stride)
    modes = ["one"] if l.kind == "fc" else ["s2_0"] if one else \
        ["s1_l", "s1_c", "s1_r"] if l.stride == 1 else ["s2_0", "s2_1", "s2_2"]
    held = None
    for g in range(l.ch_groups):
        for y in range(l.ho):
            for xg in range(-(-l.wo // N)):
                k = 0
                for c in range(l.cin):
                    for dy in range(l.kh):
                        yy = y * l.stride + dy - pt
                        w0 = xg * l.stride - (1 if l.kw == 3 and l.stride == 1 else 0)
                        cnt = 1 if l.kind == "fc" else 2 if one else 3
                        for i in range(cnt):
                            ok = 0 <= yy < l.h and 0 <= w0 + i < wd
                            addr = base + (c * l.h + yy) * wd + w0 + i if ok else None
                            if one:
                                item = (g, y, xg, k, modes[0]) if i == cnt - 1 else None
                                k += i == cnt - 1
                                yield addr, item
                            else:
                                yield addr, held
                                held = (g, y, xg, k, modes[i])
                                k += 1
    if held:
        yield None, held


class Npu:
    def __init__(self, seed=1, dma_gap=2, item_delay=1, sr_lead=8, pp=4, maps=MAP):
        # pp: assumed post-processing latency, out_c to write request
        # dma_gap: cycles per 64-bit host transfer; sr_lead: shortcut read to write
        self.pp = pp
        self.rng = np.random.default_rng(seed)
        self.act = np.zeros((4 * BANK, N), np.int64)
        self.wmem = np.zeros((2, BANK, N), np.uint8)
        self.t = 0
        self.dma_gap, self.item_delay, self.sr_lead, self.maps = dma_gap, item_delay, sr_lead, maps
        self.used = {}                    # cycle -> banks in use
        self.jobs, self.job_next = [], 0  # host port queue: (kind, words, base, not before slice done)
        self.job_pos = 0
        self.loaded, self.finished = set(), {-2, -1}
        self.y2_dead = False
        self.host_ready_at = 0
        self.stats = {"bubbles": 0, "wait_weights": 0, "max_fifo": 0}
        self.errors = []

    def claim(self, cycle, bank, who):
        u = self.used.setdefault(cycle, {})
        if bank in u:
            self.errors.append(f"cycle {cycle}: {who} and {u[bank]} on bank {bank}")
        u[bank] = who

    def host(self):
        """One host transfer attempt in the current cycle (lowest priority)."""
        if self.job_next >= len(self.jobs) or self.t < self.host_ready_at:
            return
        kind, words, base, idx = self.jobs[self.job_next]
        if kind == "w" and idx - 2 not in self.finished:
            return
        if kind == "a" and self.job_pos == 0 and idx and not self.y2_dead:
            return
        if kind == "w":
            self.wmem[idx % 2, self.job_pos] = words[self.job_pos]
        else:
            a = base + self.job_pos
            if a // BANK in self.used.get(self.t, {}):
                return                    # bank busy, wait
            self.act[a] = words[self.job_pos]
        self.host_ready_at = self.t + self.dma_gap
        self.job_pos += 1
        if self.job_pos == len(words):
            self.loaded.add((kind, idx))
            self.job_next, self.job_pos = self.job_next + 1, 0

    def layer(self, l, slice0, pad, lo):
        src, dst, add = FLOW[l.name]
        rbase, wbase = self.maps[src], self.maps[dst]
        wdo = -(-l.wo // N)
        reqs = requests(l, rbase)
        nxt = next(reqs, None)
        window = np.zeros((4, N), np.int64)     # [0] = oldest word
        arrivals, items, events = {}, {}, {}    # keyed by cycle
        item_now, rate2 = {}, l.kw == 1 and l.kind != "fc"
        A, B, L_prev = [], [], -GAP
        par = {}                                # slice group -> cycle when complete
        par_todo, par_from, cur_g = PAR_WORDS, self.t, 0
        parregs, pend = None, 0
        t0, end = self.t, self.t
        while nxt or items or events or item_now or pend:
            t = self.t
            # --- weight port: one item or one parameter word ---
            it = item_now.pop(t, None)
            if it:
                g, y, xg, k, mode = it
                self_bank = (slice0 + g) % 2
                items[t + RD_LAT] = (it, self.wmem[self_bank, k].view(np.int8).astype(np.int64))
                if k == l.k - 1 and y == l.ho - 1 and xg == wdo - 1 and par_todo:
                    self.errors.append(f"{l.name}: slice {g} ends before its parameters are read")
            elif par_todo and t >= par_from and ("w", slice0 + cur_g) in self.loaded:
                par_todo -= 1
                if not par_todo:
                    raw = self.wmem[(slice0 + cur_g) % 2, l.k:l.k + PAR_WORDS]
                    parregs_next = (cur_g, raw[0:4].reshape(-1).view(np.int32).copy(),
                                    raw[4:8].reshape(-1).view(np.int32).copy(), raw[8].copy())
                    par[cur_g] = t + RD_LAT
                    events.setdefault(t + RD_LAT, []).append(("par", parregs_next))
            # --- activation read port ---
            free_slot = par_todo and t + 1 >= par_from and not rate2 and \
                ("w", slice0 + cur_g) in self.loaded
            if nxt and not free_slot:
                addr, item = nxt
                if item and ("w", slice0 + item[0]) not in self.loaded:
                    self.stats["wait_weights"] += 1
                elif src == "img" and ("a", self.image) not in self.loaded:
                    self.stats["wait_weights"] += 1
                else:
                    if addr is None:
                        arrivals[t + RD_LAT] = np.full(N, pad)
                    else:
                        self.claim(t, addr // BANK, "array read")
                        arrivals[t + RD_LAT] = self.act[addr].copy()
                    if item:
                        item_now[t + self.item_delay] = item
                    nxt = next(reqs, None)
            elif nxt:
                self.stats["bubbles"] += 1
            # --- registered outputs to the array: window of the cycle before ---
            if t in items:
                (g, y, xg, k, mode), wa = items.pop(t)
                off, step = ALIGN[mode]
                A.append(wa)
                B.append(self.win_prev.reshape(-1)[off:off + 8 * step:step][:N])
                if k == l.k - 1:                    # in_last in cycle t
                    if len(A) != l.k:
                        self.errors.append(f"{l.name}: block has {len(A)} items")
                    if t - L_prev < GAP:
                        self.errors.append(f"{l.name}: in_last only {t - L_prev} cycles apart")
                    L_prev = t
                    C = np.array(A).T @ np.array(B)
                    A, B = [], []
                    for q in range(N):
                        i = N - 1 - q
                        ch = g * N + i
                        if ch >= l.cout:
                            continue
                        a = wbase + (ch * l.ho + y) * wdo + xg
                        row = t + 2 * N + 2 + q     # out_valid cycle of this row
                        if add:                     # shortcut read, sr_lead before the writes
                            events.setdefault(t + 2 * N + 2 + self.pp - self.sr_lead + q, []).append(("sr", a))
                        events.setdefault(row, []).append(("row", g, i, a, C[i], add))
                        pend += 1
                    if y == l.ho - 1 and xg == wdo - 1:
                        self.finished.add(slice0 + g)
                        # old parameters are used up to 3 cycles after the last row
                        cur_g, par_todo = g + 1, PAR_WORDS if g + 1 < l.ch_groups else 0
                        par_from = t + 3 * N + 1 + 3 + 1 - RD_LAT
            # --- window register ---
            self.win_prev = window.copy()
            if t in arrivals:
                pass
            if t + 1 in arrivals:                   # visible in the next cycle
                window = np.vstack([window[1:], arrivals.pop(t + 1)])
            # --- post-processing: shortcut reads, rows, writes ---
            for e in events.pop(t, []):
                if e[0] == "par":
                    parregs = e[1]
                elif e[0] == "sr":
                    self.claim(t, e[1] // BANK, "shortcut read")
                    self.fifo.append((t + RD_LAT, self.act[e[1]].copy()))
                    self.stats["max_fifo"] = max(self.stats["max_fifo"], len(self.fifo))
                elif e[0] == "row":
                    _, g, i, a, acc, add_ = e
                    if parregs is None or parregs[0] != g:
                        self.errors.append(f"{l.name}: row of slice {g} without its parameters")
                        return
                    v = requant(acc, parregs[1][i], parregs[2][i], int(parregs[3][i]), lo)
                    events.setdefault(t + self.pp, []).append(("wr", a, v, add_))
                else:
                    _, a, v, add_ = e
                    if add_:
                        ready, s = self.fifo.pop(0)
                        if ready > t:
                            self.errors.append(f"{l.name}: shortcut word late")
                        v = np.clip(v + s, lo, 127)
                    self.claim(t, a // BANK, "result write")
                    self.act[a] = v
                    pend -= 1
                    end = t
            self.host()
            self.used.pop(t, None)
            self.t += 1
            if len(self.errors) > 3:
                return
        self.t = end + 1
        return self.t - t0

    def read_map(self, base, c, h, w):
        wd = -(-w // N)
        return self.act[base:base + c * h * wd].reshape(c, h, wd * N)[:, :, :w].copy()

    def run(self, images=1, extra=None, only=None):
        """Run images; returns (cycles per image, mismatching layers)."""
        net = resnet8()
        rng = self.rng
        wts = {l.name: Weights(l, rng) for l in net}
        pads = {l.name: int(rng.integers(-20, 20)) for l in net}
        lo = -128
        imgs = [rng.integers(-128, 128, (3, 32, 32)) for _ in range(images + 1)]
        # host queue
        slices = [(l, g) for l in net for g in range(l.ch_groups)]
        ns = len(slices)
        self.jobs.append(("a", imgs[0].reshape(-1, N), self.maps["img"], 0))
        for n in range(images + 1):
            for s, (l, g) in enumerate(slices):
                self.jobs.append(("w", wts[l.name].slice(l, g), 0, n * ns + s))
                if s == IMG_AFTER_SLICE and n < images:
                    self.jobs.append(("a", imgs[n + 1].reshape(-1, N), self.maps["img"], n + 1))
        self.fifo, self.win_prev = [], np.zeros((4, N), np.int64)
        bad, per_layer, ends = [], {}, []
        for n in range(images + 1):
            self.image, maps, s0 = n, {"img": imgs[n]}, n * ns
            self.y2_dead = False
            for l in net:
                if n == images and l.name != "conv1":
                    break                 # of the last image only the first layer
                src, dst, add = FLOW[l.name]
                self.y2_dead = l.name.startswith("s3") or l.name == "fc"
                if l.name == "fc":        # average pooling through the pr / pw ports
                    x3 = self.read_map(self.maps["x3"], 64, 8, 8)
                    avg = (x3.sum((1, 2)) + 32) >> 6
                    for i in range(512):  # one word read per cycle, 64 words written
                        self.claim(self.t, (self.maps["x3"] + i) // BANK, "pool read")
                        if i % 8 == 7:
                            self.claim(self.t, (self.maps["v"] + i // 8) // BANK, "pool write")
                            self.act[self.maps["v"] + i // 8] = [avg[i // 8]] + [99] * 7
                        self.host()
                        self.used.pop(self.t)
                        self.t += 1
                    self.t += RD_LAT + self.pp
                    maps["v"] = ((maps["x3"].sum((1, 2)) + 32) >> 6).reshape(64, 1, 1)
                ref = reference(l, wts[l.name], maps[src], pads[l.name], lo, maps[dst] if add else None)
                cyc = self.layer(l, s0, pads[l.name], lo)
                if self.errors:
                    return ends, [l.name], per_layer
                got = self.read_map(self.maps[dst], l.cout, l.ho, l.wo)
                if not np.array_equal(got, ref):
                    bad.append(f"image {n} {l.name}")
                    if only:
                        return ends, bad, per_layer
                maps[dst] = ref
                if n < images:
                    per_layer[l.name] = cyc   # last full image: steady state
                s0 += l.ch_groups
            ends.append(self.t)
        return ends, bad, per_layer


def main():
    t = time.time()
    ok = True
    m = Npu()
    ends, bad, per = m.run(images=2)
    est = {l.name: l.cycles() for l in resnet8()}
    print("| layer | model cycles | estimate.py |\n| --- | --- | --- |")
    for k, v in per.items():
        print(f"| {k} | {v:,} | {est[k]:,} |")
    print(f"\nwhole image, steady state: {ends[1] - ends[0]:,} cycles "
          f"(estimate {sum(est.values()):,}, without pooling)")
    print(f"stats over two images: {m.stats}")
    print("errors:", m.errors or "none", "| wrong layers:", bad or "none")
    ok &= not m.errors and not bad

    for name, kw in {"host port 1 byte/cycle": dict(dma_gap=8),
                     "post-processing latency 1": dict(pp=1),
                     "post-processing latency 12": dict(pp=12)}.items():
        v = Npu(**kw)
        e, b, _ = v.run(images=2)
        good = not v.errors and not b
        ok &= good
        print(f"variant ({name}): " + (f"ok, {e[1] - e[0]:,} cycles" if good else f"WRONG {v.errors or b}"))

    broken = {
        "item one cycle late": dict(item_delay=2),
        "shortcut read 4 cycles before the write": dict(sr_lead=4),
        "pooled vector on top of the next image": dict(maps={**MAP, "v": 2048, "out": 4080}),
        "output of s2_a in the input bank": dict(maps={**MAP, "y2": 1024}),
    }
    for name, kw in broken.items():
        b = Npu(**kw)
        _, bad, _ = b.run(images=1, only=True)
        seen = bool(b.errors or bad)
        ok &= seen
        print(f"broken on purpose ({name}): {'caught, ' + str((b.errors or bad)[0]) if seen else 'MISSED'}")
    print(("PASS" if ok else "FAIL") + f"  {time.time() - t:.0f} s", )
    return not ok


if __name__ == "__main__":
    sys.exit(main())
