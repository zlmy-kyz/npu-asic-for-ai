"""Functional check of the mapping in model.py, on every layer of ResNet-8.

1. Cut the layer into 8x8 blocks, read activations and weights word by word
   from modelled SRAMs, multiply block by block, and compare with a direct
   convolution that shares no code with the tiling.
2. Count blocks and SRAM words, compare with the formulas in model.py.
3. Cycle by cycle: with one activation word per cycle, does every item find
   its pixels, and how many words have to be held at the same time?
4. Break the mapping on purpose; the comparison must notice.
Bank placement and cycle timing are checked in check_timing.py.
"""
import sys
import numpy as np
from model import N, GAP, pad_left, resnet8

rng = np.random.default_rng(1)


def direct(x, w, l):
    """Plain convolution, x [cin,h,w], w [cout,cin,kh,kw]."""
    pt, pl = pad_left(l.h, l.kh, l.stride), pad_left(l.w, l.kw, l.stride)
    big = np.zeros((l.cin, l.h + 2 * l.kh, l.w + 2 * l.kw), np.int64)
    big[:, pt:pt + l.h, pl:pl + l.w] = x
    win = np.lib.stride_tricks.sliding_window_view(big, (l.kh, l.kw), axis=(1, 2))
    win = win[:, ::l.stride, ::l.stride][:, :l.ho, :l.wo]
    return np.einsum("chwyx,ocyx->ohw", win, w.astype(np.int64))


def tiled(x, w, l, bug=None):
    """Same result through 8x8 blocks. Returns (output, blocks, max words per block)."""
    pt, pl = pad_left(l.h, l.kh, l.stride), pad_left(l.w, l.kw, l.stride)
    if bug == "pad":
        pl += 1
    # activation SRAM: word [c][y][x // 8] = 8 neighbouring pixels of one channel
    act = np.zeros((l.cin, l.h, -(-l.w // N), N), np.int64)
    act.reshape(l.cin, l.h, -1)[:, :, :l.w] = x
    # weight SRAM: word [group][k] = 8 output channels, k in order c, dy, dx
    groups = -(-l.cout // N)
    wmem = np.zeros((groups, l.k, N), np.int64)
    for o in range(l.cout):
        order = w[o] if bug != "order" else w[o].transpose(0, 2, 1)
        wmem[o // N, :, o % N] = order.reshape(-1)

    out = np.zeros((groups * N, l.ho, -(-l.wo // N) * N), np.int64)
    blocks = worst = 0
    for y in range(l.ho):
        for x0 in range(0, l.wo, N):
            B = np.zeros((l.k, N), np.int64)
            words = set()
            k = 0
            for c in range(l.cin):
                for dy in range(l.kh):
                    for dx in range(l.kw):
                        yy = y * l.stride + dy - pt
                        for j in range(N):
                            xx = (x0 + j) * l.stride + dx - pl
                            if x0 + j < l.wo and 0 <= yy < l.h and 0 <= xx < l.w:
                                B[k, j] = act[c, yy, xx // N, xx % N]
                                words.add((c, yy, xx // N))
                        k += 1
            worst = max(worst, len(words))
            for g in range(groups):
                out[g * N:g * N + N, y, x0:x0 + N] = wmem[g].T @ B   # C = A * B
                blocks += 1
    return out[:l.cout, :, :l.wo], blocks, worst


def window(l, rows=6):
    """Words held at once and start delay, at most one activation word per cycle.

    Words are read as late as possible: reading further ahead than needed
    would only cost registers.
    """
    if l.kind == "fc":
        return 1, 1
    pl = pad_left(l.w, l.kw, l.stride)
    worst_held = worst_delay = 0
    for x0 in range(0, l.wo, N):
        need = []                          # words used by each item
        for r in range(rows):              # a few (c, dy) rows back to back
            for dx in range(l.kw):
                xs = [(x0 + j) * l.stride + dx - pl for j in range(N) if x0 + j < l.wo]
                need.append({(r, v // N) for v in xs if 0 <= v < l.w})
        order = sorted(set().union(*need))
        step = max(1, -(-len(order) // len(need)))            # cycles per item
        first = {q: min(i for i, s in enumerate(need) if q in s) * step for q in order}
        last = {q: max(i for i, s in enumerate(need) if q in s) * step for q in order}
        arrive, t = {}, 10**9
        for q in reversed(order):                             # as late as possible
            t = min(first[q], t - 1)
            arrive[q] = t
        held = max(sum(arrive[q] <= c <= last[q] for q in order)
                   for c in range(min(arrive.values()), max(last.values()) + 1))
        # a word read in cycle t is in a register in cycle t + 1
        worst_held = max(worst_held, held)
        worst_delay = max(worst_delay, 1 - min(arrive.values()))
    return worst_held, worst_delay


def main():
    bad = 0
    print("| layer | blocks | words/block | words held | start delay | result |")
    print("| --- | --- | --- | --- | --- | --- |")
    for l in resnet8():
        x = rng.integers(-128, 128, (l.cin, l.h, l.w))
        w = rng.integers(-128, 128, (l.cout, l.cin, l.kh, l.kw))
        ref = direct(x, w, l)
        out, blocks, words = tiled(x, w, l)
        ok = np.array_equal(ref, out) and blocks == l.blocks and words == l.reads
        assert np.abs(ref).max() < 2**31
        held, delay = window(l)
        bad += not ok
        print(f"| {l.name} | {blocks} | {words} | {held} | {delay} | {'ok' if ok else 'WRONG'} |")

    caught = 0
    for bug in ("pad", "order"):
        l = resnet8()[3]                   # 3x3, stride 2
        x = rng.integers(-128, 128, (l.cin, l.h, l.w))
        w = rng.integers(-128, 128, (l.cout, l.cin, l.kh, l.kw))
        seen = not np.array_equal(direct(x, w, l), tiled(x, w, l, bug)[0])
        caught += seen
        print(f"broken on purpose ({bug}): {'caught' if seen else 'MISSED'}")
    bad += caught != 2
    print("PASS" if not bad else f"FAIL ({bad})")
    return bad


if __name__ == "__main__":
    sys.exit(main())
