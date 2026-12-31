"""Runs the cycle model of the spec draft (npu_model.py): whole ResNet-8 with
different memories, random layers, and variants that are broken on purpose.
Everything is compared with the TFLite reference kernels.

Usage: python check_cycles.py        about half a minute, 8 processes
"""
import sys
import time
from multiprocessing import Pool

import numpy as np

import npu_model as m
from check_timing import MAP, requests
from model import GAP, Layer, resnet8

SEED = 1


def net(kw, images=2, seed=SEED):
    """whole network; returns (error or None, cycles per image, latency of the first, sim data)"""
    rng = np.random.default_rng(seed)
    layers = m.resnet8_q(rng)
    sim = m.Sim(layers, **kw)
    imgs = [rng.integers(-128, 128, (3, 32, 32)) for _ in range(images)]
    try:
        ends = sim.run_images(imgs)
    except m.Err as e:
        return str(e), None, None, None
    info = dict(per=sim.per, stat=sim.stat, stream=sim.stream_words, payload=sim.payload_words,
                res=sim.results[0][0] - ends[0], shifts=(min(-s for q in layers if q.kind != m.POOL for s in q.shift),
                                                       max(-s for q in layers if q.kind != m.POOL for s in q.shift)))
    return None, (ends[1] - ends[0] if images > 1 else None), ends[0], info


def rand_layer(rng):
    kind = int(rng.integers(0, 4))
    cout = int(rng.integers(1, 25))
    while True:
        three, two = kind in (m.K33S1, m.K33S2), kind in (m.K33S2, m.K11S2)
        cin = int(rng.integers(1, 13)) if three else int(rng.choice([1, 2, 7, 16, 22, 40, 100]))
        h, wd = int(rng.integers(1, 9)), int(rng.integers(1, 5))
        if two:
            h, wd = 2 * ((h + 1) // 2), 2 * ((wd + 1) // 2)
        k = 3 if three else 1
        l = Layer("rand", "conv", h, 8 * wd, cin, k, k, 2 if two else 1, cout)
        nout = -(-cout // 8) * 8 * l.ho * -(-l.wo // 8)
        if cin * h * wd <= m.BANK and nout <= m.BANK and l.blocks * max(l.k, 22) < 8000:
            return kind, l


def rand_run(seed, bug=None, **kw):
    """random layers, one after the other, DMA of random speed; returns
    (error or None, cycles spent waiting for the distance of two blocks, without and with shortcut)"""
    rng = np.random.default_rng(1000 + seed)
    gap_waits = [0, 0]
    for _ in range(150):
        kind, l = rand_layer(rng)
        add = bool(rng.integers(2)) and l.k >= 1
        banks = rng.permutation(4)
        q = m.QLayer(l, "a", "b", add, kind, rng, bool(rng.integers(2)))
        x = rng.integers(-128, 128, (l.cin, l.h, l.w))
        old = (rng.integers(-128, 128, (l.cout, l.ho, l.wo)), float(rng.uniform(0.01, 0.1)), int(rng.integers(-128, 128)))
        want, _, _ = q.quantize(x, 0.05, int(rng.integers(-128, 128)), old)
        sim = m.Sim([q], bug=bug, wb=int(rng.choice([2, 2, 3, 10])), gap=int(rng.choice([2, 3, 8])),
                    maps={"a": int(banks[0]) * 1024, "b": int(banks[1]) * 1024}, **kw)
        sim.sl_end = len(sim.slices)
        # outside the image (only possible in the last word of a row) nothing is stored here
        sim.act[sim.maps["a"]:sim.maps["a"] + x.size // 8] = x.reshape(-1, 8)
        w8 = -(-l.wo // 8) * 8
        o8 = np.zeros((l.cout, l.ho, w8), np.int64)
        o8[:, :, :l.wo] = old[0]
        sim.act[sim.maps["b"]:sim.maps["b"] + o8.size // 8] = o8.reshape(-1, 8)
        try:
            sim.layer(q, 0)
        except m.Err as e:
            return f"{l.name} {l.cin}x{l.h}x{l.w} K={l.k}: {e}", [0, 0]
        got = sim.read_map(sim.maps["b"], want.shape)
        if not np.array_equal(got, want):
            return f"{l} add {add}: {(got != want).sum()} of {want.size} wrong", [0, 0]
        gap_waits[add] += sim.stat["wait_gap"]
    return None, gap_waits


def orders():
    """request order of the counters against the independent generator of the buffer model"""
    n = 0
    names = {"s1_l": 0}
    for name, base in (("img", 2048), ("x1", 0), ("y2", 2048)):
        for l in resnet8():
            q = {(3, 1): 0, (3, 2): 1, (1, 1): 2, (1, 2): 3}[l.kw, l.stride]
            wd = max(1, l.w // 8)
            c = dict(kind=q, wd=wd, h=l.h, cin=l.cin, slices=l.ch_groups, ch_step=l.h * wd, rbase=base,
                     out_step=l.ho * -(-l.wo // 8), wbase=base, k=l.k)
            wdo = -(-l.wo // 8)
            for a, b in zip(m.ar_gen(c), requests(l, base), strict=True):
                n += 1
                ia, ib = a[1], b[1]
                same = a[0] == b[0] and (ia is None) == (ib is None)
                if ia and same:
                    g, y, xg, k, mode = ib
                    end = k == l.k - 1
                    same = ia == (g, k, mode, k == 0, end, end and y == l.ho - 1 and xg == wdo - 1)
                if not same:
                    return f"{l.name}: {a} but {b}", n
            want = [base + ((g * 8 + i) * l.ho + y) * wdo + x for g in range(l.ch_groups) for y in range(l.ho)
                    for x in range(wdo) for i in range(7, -1, -1)]
            if list(m.out_addr_gen(c)) != want:
                return f"{l.name}: write addresses", n
    return None, n


def job(a):
    kind, name, arg = a
    t = time.time()
    r = net(**arg) if kind == "net" else rand_run(*arg[:2], **(arg[2] if len(arg) > 2 else {})) if kind == "rand" else orders()
    return kind, name, r, time.time() - t


def main():
    good = {
        "base: 4 bytes per cycle": dict(kw={}),
        "burst of 16 words, 30 cycles in front of each": dict(kw=dict(lat=30)),
        "2 bytes per cycle": dict(kw=dict(gap=4)),
        "1 byte per cycle": dict(kw=dict(gap=8)),
        "1/2 byte per cycle": dict(kw=dict(gap=16)),
        "1/4 byte per cycle": dict(kw=dict(gap=32)),
        "all weights on chip (WB = 10)": dict(kw=dict(wb=10, resident=True)),
        "next image during s3_b": dict(kw=dict(img_at="s3_b")),
        "next image during s3_b, 1 byte per cycle": dict(kw=dict(img_at="s3_b", gap=8)),
        "slice messages 4 cycles later": dict(kw=dict(load2use=8, free2load=8)),
        "other numbers (seed 2)": dict(kw={}, seed=2),
    }
    T = m.Sim.T
    bad = {
        "shortcut read 1 cycle later": dict(kw=dict(pr_at=T["pr_at"] + 1)),
        "second pass of the multiplier 1 cycle earlier": dict(kw=dict(x2=T["x2"] - 1)),
        "parameters 1 cycle earlier": dict(kw=dict(par=T["par"] - 1)),
        "only 3 rows can wait": dict(kw=dict(queue=3)),
        "slice given back after its first block": dict(kw=dict(bug="free_early")),
        "slice used when its first word is there": dict(kw=dict(bug="use_early")),
        "next image loaded during s2_a": dict(kw=dict(img_at="s2_a")),
        "last item does not wait for the parameters": dict(kw=dict(bug="no_param_wait")),
        "output of s2_a in the input bank": dict(kw=dict(maps={**MAP, "y2": 1024})),
        "pooled vector on top of the next image": dict(kw=dict(maps={**MAP, "v": 2048, "out": 4080})),
    }
    worse = {                               # only small layers show it
        "shortcut layers 22 cycles apart": dict(gap_add=22),
        "shortcut layers 31 cycles apart": dict(gap_add=31),
    }
    jobs = [("net", k, v) for k, v in good.items()] + [("net", "!" + k, {**v, "images": 2}) for k, v in bad.items()]
    jobs += [("rand", f"random layers {s}", (s,)) for s in range(8)]
    jobs += [("rand", "!in_last without the 22-cycle rule", (0, "no_gap")), ("order", "request order", 0)]
    jobs += [("rand", "!" + k, (0, None, v)) for k, v in worse.items()]
    t = time.time()
    with Pool(8) as p:
        res = p.map(job, jobs, chunksize=1)
    ok = True
    base = None
    for kind, name, r, dt in res:
        if kind == "order":
            ok &= r[0] is None
            print(f"counters against requests() of buffer_v0: {r[0] or 'identical'}, {r[1]:,} requests")
        elif kind == "rand" and name[0] != "!":
            ok &= r[0] is None and min(r[1]) > 0
            print(f"{name}: {r[0] or '150 layers right'}, {r[1]} cycles waiting for the distance of two blocks (without, with shortcut)")
        elif name[0] == "!":
            ok &= r[0] is not None
            print(f"broken on purpose ({name[1:]}): {'caught, ' + r[0] if r[0] else 'MISSED'}")
        else:
            ok &= r[0] is None
            if r[0]:
                print(f"{name}: WRONG {r[0]}")
                continue
            base = base or r
            print(f"{name}: {r[1]:,} cycles per image, first image {r[2]:,}, {r[3]['stat']}")
    if base and base[3]:
        old = {"conv1": 6963, "s1_a": 36915, "s1_b": 36915, "s2_a": 18501, "s2_1x1": 4129, "s2_b": 36933, "s3_a": 18537,
               "s3_1x1": 4129, "s3_b": 37595, "pool": 519, "fc": 178}
        print("\n| layer | now | buffer spec | more |\n| --- | --- | --- | --- |")
        for k, v in base[3]["per"].items():
            print(f"| {k} | {v:,} | {old[k]:,} | {v - old[k]:+} |")
        i = base[3]
        print(f"sum {sum(i['per'].values()):,}; result in memory {i['res']} cycles after the last layer; stream "
              f"{i['stream']:,} words, on chip {i['payload']:,} words; right shifts {i['shifts']}")
    print(("PASS" if ok else "FAIL") + f"  {time.time() - t:.0f} s")
    return not ok


if __name__ == "__main__":
    sys.exit(main())
