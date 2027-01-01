"""Files for tb_npu.sv, made with the conversion tool from the official model:
  mem.hex     the external memory: weight stream and images, 64-bit words with addresses
  expect.hex  the right result of every layer of every image (expect.bin of the tool)
  layers.txt  per layer: address, words, channels, height, words per row, valid bytes, offset in words
  rand<K>.hex, rand<K>.txt   random layers with random data, K = 1, 2; each is a network of its
              own (average pooling: behind a convolution). Half of them have extreme scales. They reach what the official model never uses: all window kinds with and
              without a shortcut, all scales, limits and zero points. The "image" fills the whole
              activation buffer, also with the map that the shortcut adds; the result is the map.
              hex: weight stream, 4096 image words, result, one layer after the other
              txt: offset, words of the stream, address of the result, its words, valid bytes
Usage: python npu_files.py OUTDIR
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "tools"), str(HERE.parent / "calc"), str(HERE)]
import convert                                                 # noqa: E402
from check_official import FILE, images                        # noqa: E402
from tflite_file import load                                   # noqa: E402

BANK = 1024
WGT, IMG, N_IMG = 0x400, 0x3000, 4          # word addresses, the same as in tb_npu.sv


def hexfile(path, parts):
    with open(path, "w", newline="\n") as f:
        for at, data in parts:
            f.write(f"@{at:x}\n" + "\n".join(f"{w:016x}" for w in np.frombuffer(data, "<u8").tolist()) + "\n")


def conv_and_pool(rng):
    """a random convolution and the average of its result: pooling cannot be the first layer,
    it does not wait for the image; returns (layers, input, result)"""
    import npu_model as m
    from sys_trace import pool_layer
    while True:
        pool = pool_layer(rng, "b", "c")
        h, w, c = pool.l.h, pool.l.w, pool.l.cin
        kind, k = ((m.K33S1, 3), (m.K11S1, 1))[rng.integers(2)]
        cin = int(rng.integers(1, 5))
        if -(-c // 8) * h * w > BANK or cin * h * w // 8 > BANK:
            continue
        conv = m.QLayer(m.Layer("rand", "conv", h, w, cin, k, k, 1, c), "a", "b", False, kind, rng, bool(rng.integers(2)))
        x = rng.integers(-128, 128, (cin, h, w))
        try:
            y, _, _ = conv.quantize(x, 0.05, int(rng.integers(-128, 128)))
        except AssertionError:              # the random scales make numbers larger: not supported
            continue
        return [conv, pool], x, pool.expect(y)


def extreme(rng, q, x, old):
    """Scales no real model has, allowed by the spec; changes q, returns (old map, result).
    With a shortcut: one of the two maps is zero (= its zero point), the other one is made so
    small that its last bits and their rounding are the result. Without: a bias of any size up
    to 2^30 and the shift that belongs to it, so that all columns of the multiplier are used."""
    l, big31 = q.l, lambda n: [int(v) for v in rng.integers(1 << 30, 1 << 31, n)]
    if q.is_add:
        q.old_big = bool(rng.integers(2))
        half, small = (1 << 30, 0), (big31(1)[0], -int(rng.integers(18, 25)))
        q.add_p = (half, small, None) if q.old_big else (small, half, None)
        q.add_p = (*q.add_p[:2], (big31(1)[0], -int(rng.integers(0, 4))))
        q.zp_sum = int(rng.integers(-30, 31))
        if q.old_big:
            old = np.full_like(old, q.zp_old)
        else:
            q.w[:], q.bias[:] = 0, 0
    else:
        bits = rng.integers(8, 31, l.cout)
        q.bias = np.array([int(rng.integers(-(1 << int(b)), 1 << int(b))) for b in bits], np.int64)
        q.mult = big31(l.cout)
        q.shift = [-int(min(31, max(0, b - 7 + rng.integers(-1, 2)))) for b in bits]
    return old, q.expect(x, old)


def random_layers(seed, count=66):
    import npu_model as m
    from sys_trace import random_layer
    rng = np.random.default_rng(500 + seed)
    words, lines, at, kinds = [], [], 0, {}
    for i in range(count):
        if i % 11 == 10:                    # every eleventh: with average pooling behind it
            qs, x, want = conv_and_pool(rng)
        else:
            q, x, old, want = random_layer(rng)
            if i % 2:
                old, want = extreme(rng, q, x, old)
            qs = [q]
        at_ = dict(zip("abc", (int(k) * BANK for k in rng.permutation(4))))
        a, b = at_["a"], at_[qs[-1].dst]
        slices = [p for n, q in enumerate(qs)
                  for p in q.payloads(q.settings(at_[q.src], at_[q.dst], img_free=n == 0, last=q is qs[-1]))]
        stream = b"".join((len(p) | (p is slices[-1]) << 11 | m.MAGIC << 56).to_bytes(8, "little") + p.astype(np.uint8).tobytes() for p in slices)
        act = rng.integers(0, 256, (4 * BANK, 8), np.uint8)
        put = lambda base, v: act.__setitem__(slice(base, base + v.size // 8), v.astype(np.int8).view(np.uint8).reshape(-1, 8))    # noqa: E731
        put(a, x)
        cout, ho, wo = want.shape
        row = -(-wo // 8) * 8
        if qs[0].is_add:
            o8 = rng.integers(-128, 128, (cout, ho, row))
            o8[:, :, :wo] = old
            put(b, o8)
        w8 = np.zeros((cout, ho, row), np.int8)
        w8[:, :, :wo] = want
        parts = [stream, act.tobytes(), w8.tobytes()]
        lines.append(f"{at} {len(stream) // 8} {b} {w8.size // 8} {min(wo, 8)}\n")
        words += [np.frombuffer(p, "<u8") for p in parts]
        at += sum(len(p) for p in parts) // 8
        for q in qs:
            kinds[q.kind, bool(q.is_add)] = kinds.get((q.kind, bool(q.is_add)), 0) + 1
    assert len(kinds) == 9, kinds
    print(f"random layers {seed}: {sum(kinds.values())} layers in {count} networks, all 9 kinds, {at} words")
    return np.concatenate(words), lines


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    tensors, ops, inputs, _ = load(FILE)
    stream, desc = convert.convert(tensors, ops, inputs)
    imgs = [images()[i] for i in (4, 0, 5, 6)][:N_IMG]
    hexfile(out / "mem.hex", [(WGT, stream)] + [(IMG + 0x200 * i, x.astype(np.int8).tobytes()) for i, x in enumerate(imgs)])
    hexfile(out / "expect.hex", [(0, b"".join(convert.expected(tensors, ops, desc, x)[0] for x in imgs))])
    (out / "layers.txt").write_text("".join(
        f"{d['address']} {d['words']} {d['channels']} {d['height']} {d['words_per_row']} {d['valid_bytes']} {d['expect_offset'] // 8}\n"
        for d in desc["layers"]), newline="\n")
    for seed in (1, 2):
        data, lines = random_layers(seed)
        hexfile(out / f"rand{seed}.hex", [(0, data.tobytes())])
        (out / f"rand{seed}.txt").write_text("".join(lines), newline="\n")
    print(f"{N_IMG} images, {len(desc['layers'])} layers, {desc['words']} words, {desc['expect_bytes']} bytes of results per image")


if __name__ == "__main__":
    main()
