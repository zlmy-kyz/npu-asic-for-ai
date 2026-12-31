"""Writes the test vectors for npu_pp on its own (C1, C2 of the spec): one record
per cycle with all inputs and with what every output must be. tb_pp.sv plays them.

Usage: python pp_vectors.py KIND SEED OUTFILE ROWS
  KIND  random   layers with random settings; numbers chosen as in x_values()
        pool     every sum that 64 pixels can have, then random map sizes
        reset    resets in the middle of the work, everything after them must be right

The expected numbers come from ../calc/tflite_ref.py, which follows the sources of
TFLite and not the formulas of the hardware; the cycles come from the spec.
Inputs that are not valid are random garbage.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "calc"))
import tflite_ref as ref                                       # noqa: E402

N, REC = 8, 80                      # record: bytes, see tb_pp.sv
F_RUN, F_PAR, F_ROW, F_PR, F_SR, F_PW, F_CHECK = (1 << i for i in range(7))
FLAGS, ROW, IN_A, OUT_C, PR, PW, CFG = 0, 1, 2, 10, 42, 50, 58
CFG_LEN = 20
I32 = np.iinfo(np.int32)
GAP, GAP_ADD, FIRST = 22, 32, 8     # rows of two blocks, with shortcut; last row to the next parameter word


def cfg_bytes(c):
    """settings of a layer as they lie in the records of both testbenches"""
    b = bytearray(CFG_LEN)
    b[0:2] = int(c.get("ch_step", 0)).to_bytes(2, "little")
    b[2] = c.get("pool", 0) | c.get("add", 0) << 1 | c.get("old_big", 0) << 2
    for i, f in enumerate(("zp_out", "lo", "hi", "zp_old", "zp_sum", "sum_lo", "sum_hi")):
        b[3 + i] = int(c.get(f, 0)) & 0xFF
    b[10:14] = int(c.get("m_in", 0)).to_bytes(4, "little")
    b[14:18] = int(c.get("m_sum", 0)).to_bytes(4, "little")
    b[18], b[19] = int(c.get("s_in", 0)), int(c.get("s_sum", 0))
    return np.frombuffer(bytes(b), np.uint8)


class Vectors:
    def __init__(self, seed, cycles):
        self.rng = np.random.default_rng(seed)
        self.r = self.rng.integers(0, 256, (cycles, REC), np.uint8)
        self.r[:, FLAGS] = F_RUN | F_CHECK
        self.r[:3, FLAGS] = 0       # reset; the outputs are defined from the cycle after the first edge on
        self.r[3, FLAGS] = F_RUN | F_CHECK
        self.t = 4                  # first free cycle
        self.numbers = 0

    def put(self, t, off, data):
        data = np.asarray(data)
        self.r[t, off:off + data.shape[-1]] = data

    def flag(self, t, f):
        self.r[t, FLAGS] |= f

    def params(self, t, words, spread):
        """9 words from cycle t on, returns the cycle after the last one"""
        for w in words:
            t += int(self.rng.integers(0, 3)) if spread else 0
            self.put(t, IN_A, w)
            self.flag(t, F_PAR)
            t += 1
        return t

    def layer(self, c, slices):
        """slices: list of (parameter words, out_c [block, 8 rows, 8], old or None, expected bytes)"""
        t0, rng = self.t, self.rng
        lat = 24 if c["add"] else 8                             # n = 0 .. 7: row in t+n, result in t+2n+lat
        t_par, t_row, end = t0, t0, t0
        for words, acc, old, want in slices:
            t_row = max(t_row, self.params(t_par, words, rng.integers(2)))
            for b in range(len(acc)):
                t = t_row + np.arange(8)
                t2 = t + np.arange(8)
                row = 7 - np.arange(8)
                self.put(t, OUT_C, acc[b][row].astype("<i4").view(np.uint8).reshape(8, 32))
                self.r[t, ROW] = row
                self.flag(t, F_ROW)
                if c["add"]:
                    self.flag(t2 + 7, F_SR)
                    self.flag(t2 + 11, F_PR)
                    self.put(t2 + 11, PR, old[b][row].astype(np.int8).view(np.uint8))
                self.flag(t2 + lat, F_PW)
                self.put(t2 + lat, PW, want[b][row].astype(np.int8).view(np.uint8))
                self.numbers += 64
                end = t_row + 14 + lat
                t_par = t_row + 7 + FIRST                       # the bias of the last row is still needed
                t_row += (GAP_ADD if c["add"] else GAP) + (int(rng.integers(0, 9)) if rng.integers(2) else 0)
        self.r[t0:end + 1, CFG:CFG + CFG_LEN] = cfg_bytes(c)
        self.t = end + 1

    def pool(self, x, zeros=True):
        """x [channels, words per channel, 8]"""
        rng, (ch, step, _) = self.rng, x.shape
        t0 = self.t
        e = int(np.log2(step * 8))
        others = np.zeros(7, np.int64) if zeros else rng.integers(0, 1 << 31, 7)
        t = self.params(t0, param_words(np.r_[0, others], np.r_[1 << 30, others], np.r_[e, others % 32]), False)
        want = ref.average_pool(x.reshape(ch, step, 8))
        for c in range(ch):
            for w in range(step):
                if rng.random() < 0.05:
                    t += int(rng.integers(1, 4))
                self.put(t, PR, x[c, w].astype(np.int8).view(np.uint8))
                self.flag(t, F_PR)
                t += 1
            self.flag(t - 1 + 10, F_PW)
            self.put(t - 1 + 10, PW, np.r_[want[c], np.zeros(7, np.int64)].astype(np.int8).view(np.uint8))
            self.numbers += 1
        self.r[t0:t + 10, CFG:CFG + CFG_LEN] = cfg_bytes(dict(pool=1, ch_step=step, lo=-128, hi=127))
        self.t = t + 10

    def write(self, path):
        n = self.t + 20
        assert n <= len(self.r), "more cycles needed"
        self.r[self.t:n, CFG:CFG + CFG_LEN] = 0
        self.r[:n, ::-1].tofile(path)           # $fread puts the first byte on top


def param_words(bias, mult, shift):
    return np.concatenate((np.asarray(bias).astype("<i4").view(np.uint8), np.asarray(mult).astype("<u4").view(np.uint8),
                           np.asarray(shift).astype(np.uint8))).reshape(9, 8)


# ------------------------------------------------------------------ numbers
def scale(rng, n):
    """multipliers and shifts: usual ones, any, and the corners"""
    kind = rng.integers(0, 4, n)
    m = np.where(kind < 2, rng.integers(1 << 30, 1 << 31, n), rng.integers(0, 1 << 31, n))
    m = np.where(kind == 3, rng.choice([0, 1, 1 << 30, (1 << 31) - 1, (1 << 30) + 1], n), m)
    e = np.where(kind == 0, rng.integers(5, 12, n), rng.integers(0, 32, n))
    return m, e


def edge(y, m, e, d):
    """x next to the place where the result steps from y to y + 1: hi is rounded
    first, so x * m = ((y + 1/2) * 2^e - 1/2) * 2^31 (for e = 0: hi steps itself)"""
    out = np.zeros(np.broadcast(y, m).shape, np.int64)
    for i, (yy, mm, ee, dd) in enumerate(zip(*(np.broadcast_to(a, out.shape).ravel().tolist() for a in (y, m, e, d)))):
        step = (((2 * yy + 1) << ee) - 1) << 30
        out.flat[i] = max(min(step // max(mm, 1) + dd, 1 << 40), -(1 << 40))
    return out


def x_values(rng, m, e, shape):
    """sums with bias, [.., 8 columns] for channels with multiplier m and shift e"""
    m, e = m[None, :, None], e[None, :, None]
    y = rng.integers(-300, 300, shape)
    usual = np.rint(y * 2.0 ** (31 + e) / np.maximum(m, 1)) + rng.integers(-50, 51, shape)
    ties = edge(rng.integers(-130, 130, shape), m, e, rng.integers(-1, 3, shape))
    corner = rng.choice([I32.min, I32.min + 1, -1, 0, 1, I32.max - 1, I32.max], shape)
    anything = rng.integers(I32.min, I32.max + 1, shape)
    kind = rng.choice(4, shape, p=[0.35, 0.45, 0.05, 0.15])
    return np.clip(np.choose(kind, [usual, ties, corner, anything]), I32.min, I32.max).astype(np.int64)


def mbqm(x, m, e):
    """ref.mbqm with an own multiplier and right shift for every element"""
    return ref.rounding_divide_by_pot(ref.srdhm(x, m), e)


def clamp_range(rng, zp):
    k = rng.integers(4)
    lo = [-128, zp, int(rng.integers(-128, 128)), int(rng.integers(-128, 0))][k]
    hi = 127 if k < 2 else int(rng.integers(lo, 128))
    return lo, hi


def random_layer(v, rows):
    rng = v.rng
    s8 = lambda: int(rng.choice([-128, 127, 0, *rng.integers(-128, 128, 5)]))       # noqa: E731
    c = dict(add=int(rng.random() < 0.6), old_big=int(rng.integers(2)), zp_out=s8(), zp_old=s8(), zp_sum=s8())
    c["lo"], c["hi"] = clamp_range(rng, c["zp_out"])
    c["sum_lo"], c["sum_hi"] = clamp_range(rng, c["zp_sum"])
    kind = rng.integers(3)
    if kind == 0:                   # as in the official model
        c["m_in"], c["s_in"] = int(rng.integers(1 << 30, 1 << 31)), int(rng.integers(1, 6))
        c["m_sum"], c["s_sum"] = int(rng.integers(1 << 30, 1 << 31)), int(rng.integers(16, 20))
    elif kind == 1:
        # Bit 0 of m_in must count. Scales nearly equal, inputs that nearly cancel and
        # a sum that is not scaled down; m_in such that the difference d0 of the
        # smaller input gives another number if bit 0 is 0 instead of 1.
        m = (1 << 31) - np.arange(1, 1 << 12, 2)
        good = m[:0]
        while not len(good):        # not every difference has one
            d0 = int(rng.integers(64, 128))
            a, b = (mbqm(np.full(m.shape, d0 << 20), x, 1) for x in (m, m - 1))
            good = m[a != b]
        c["m_in"], c["s_in"] = int(rng.choice(good)), 1
        c["m_sum"], c["s_sum"] = int(rng.integers(3 << 29, 1 << 31)), 0
        c["zp_out"], c["lo"], c["hi"], c["zp_old"] = 0, -128, 127, int(rng.integers(-1, 2))
    else:
        (c["m_in"], c["m_sum"]), (c["s_in"], c["s_sum"]) = (x.tolist() for x in scale(rng, 2))
    slices = []
    while rows > 0:
        blocks = int(rng.integers(1, 9))
        rows -= 8 * blocks
        m, e = scale(rng, 8)
        if kind == 1:
            e = rng.integers(6, 10, 8)
        x = x_values(rng, m, e, (blocks, 8, 8))
        if kind == 1:
            y = np.where(rng.random(x.shape) < 0.5, d0 if c["old_big"] else -d0, rng.integers(-127, 128, x.shape))
            x = np.where(rng.random(x.shape) < 0.8, np.rint(y * 2.0 ** (31 + e[:, None]) / np.maximum(m[:, None], 1)).astype(np.int64), x)
        bias = np.where(rng.integers(2, size=8), rng.integers(-1 << 20, 1 << 20, 8), rng.integers(I32.min, I32.max + 1, 8))
        acc = np.clip(x - bias[None, :, None], I32.min, I32.max)
        x = acc + bias[None, :, None]
        want = np.clip(mbqm(x, m[None, :, None], e[None, :, None]) + c["zp_out"], c["lo"], c["hi"])
        old = None
        if c["add"]:
            old = rng.integers(-128, 128, x.shape)
            if kind == 1:           # the two inputs nearly cancel
                old = np.clip(c["zp_old"] - want + rng.choice([0, 0, 0, 1, -1], x.shape), -128, 127)
            half, small = (1 << 30, 0), (c["m_in"], -c["s_in"])
            p = (half, small) if c["old_big"] else (small, half)
            want = ref.add(old, want, c["zp_old"], c["zp_out"], (*p, (c["m_sum"], -c["s_sum"])),
                           c["zp_sum"], c["sum_lo"], c["sum_hi"])
        slices.append((param_words(bias, m, e), acc, old, want))
    v.layer(c, slices)


def pixels(rng, total, n):
    """n signed bytes with the given sum, in random order"""
    base, rest = divmod(total, n)
    x = np.full(n, base) + (np.arange(n) < rest)
    for _ in range(4):              # move amounts between pairs
        a, b = rng.permutation(n).reshape(2, -1) if n > 1 else ([], [])
        if n > 1:
            top = np.minimum(127 - x[a], x[b] + 128)
            d = rng.integers(0, top + 1)
            x[a] += d
            x[b] -= d
    return rng.permutation(x)


def main():
    kind, seed, path, rows = sys.argv[1], int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
    v = Vectors(seed, 200 + (rows * 7 if kind != "pool" else 185_000))
    rng = v.rng
    if kind == "random":
        done = 0
        while done < rows:
            n = min(int(rng.integers(8, 400)), rows - done)
            random_layer(v, n)
            done += n + 64
    elif kind == "pool":
        sums = np.arange(-8192, 8129) if rows == 0 else rng.integers(-8192, 8129, rows)
        x = np.stack([pixels(rng, int(s), 64) for s in rng.permutation(sums)]).reshape(-1, 8, 8)
        for part in np.array_split(x, max(1, len(x) // 1000)):
            v.pool(part)
        for _ in range(12):         # other sizes; the parameters of the other channels must not matter
            step = 1 << int(rng.integers(1, 10))        # a result takes the lanes 2 cycles
            x = rng.choice([rng.integers(-128, 128, (5, step, 8)), np.full((5, step, 8), -128), np.full((5, step, 8), 127)])
            v.pool(x, zeros=False)
            if rng.integers(2):
                random_layer(v, 16)
        for value in (-128, 127):   # the largest map the buffer can hold: 16 KB
            v.pool(np.full((1, 2048, 8), value))
    else:
        for _ in range(max(1, rows // 40)):
            t0 = v.t
            random_layer(v, 40) if rng.integers(2) else v.pool(rng.integers(-128, 128, (3, 8, 8)))
            cut = int(rng.integers(t0 + 1, v.t))        # everything from here on is lost
            n = int(rng.integers(1, 4))
            v.r[cut:v.t + 4, FLAGS] = F_RUN | F_CHECK
            v.r[cut:cut + n, FLAGS] &= ~F_RUN & 0xFF    # valid inputs in a reset cycle must be ignored
            v.r[cut:cut + n, FLAGS] |= rng.integers(0, 2, n, np.uint8) * F_ROW | rng.integers(0, 2, n, np.uint8) * F_PAR
            # the outputs of the first reset cycle still belong to the time before
            v.r[cut, FLAGS] &= ~F_CHECK & 0xFF
            v.t = cut + n
    v.write(path)
    print(f"{kind} {seed}: {v.t} cycles, {v.numbers} results")


if __name__ == "__main__":
    main()
