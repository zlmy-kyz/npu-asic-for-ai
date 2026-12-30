"""Writes the trace for the controller and for the whole chain: one record per cycle
with every request of controller and DMA, as the cycle model of the spec
(../calc/npu_model.py) makes them, with the messages between the two, and with what
the post-processing must do. tb_sys.sv and tb_ctrl.sv play the records.

Usage: python sys_trace.py KIND SEED OUTFILE [BREAK]
  KIND  resnet8   the official model, one image (and the start of the next one),
                  weights and image come in through the DMA port; SEED picks the image
        layers    60 random layers, one after the other, with a reset in between
        nets      only for tb_ctrl.sv: random networks, 3 images each, with stops in
                  between; weight banks: net_wb(SEED). The numbers mean nothing there
        cuts      only for tb_ctrl.sv: the same, cut off by a reset at random places
  BREAK     a mistake in the trace, to show that the testbenches notice it:
            lost_pixels (one image word is not written), late_parameters (one cycle)

Inputs that are not valid are random garbage. The model compares its own results
with calc/tflite_ref.py while it runs (not for nets).
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "calc"), str(HERE)]
import npu_model as m                                          # noqa: E402
from pp_vectors import cfg_bytes                               # noqa: E402

REC, RD = 80, 3
BITS = ("rst_n", "ar", "ar_pad", "it", "it_par", "it_first", "it_last", "pr",           # byte 0
        "h", "h_we", "h_sel", "par_we", "sr", "pw", "h_rv", "",                         # byte 1
        "wt_loaded", "img_loaded", "wt_free", "img_free", "net_done", "cfg", "par", "",  # byte 58
        "run", "resident", "wt_all", "stop_en", "resume", "stopped")                    # byte 59
F = {n: 1 << i for i, n in enumerate(BITS) if n}
MODE = {"s1_l": 0, "s1_c": 1, "s1_r": 2, "s2_0": 3, "s2_1": 4, "s2_2": 5, "one": 6}


def net_wb(seed):
    return (2, 3, 10)[seed % 3]


def records(trace, cycles, rng, start, levels=None):
    """events of the model -> records; start: reset cycles in front. The model is 2
    cycles later: its first DMA write, done in cycle 0, is requested in cycle -1."""
    r = rng.integers(0, 256, (cycles, REC), np.uint8)
    flags = np.full(cycles, F["rst_n"] | F["run"], np.int64)
    flags[:start] = F["run"]
    start += 2
    num = lambda t, off, v, n=2: r.__setitem__((t, slice(off, off + n)), np.frombuffer(int(v).to_bytes(n, "little"), np.uint8))    # noqa: E731
    cfg_from = None
    r[:, 38:58] = 0
    for t, port, *a in sorted(trace, key=lambda e: e[0]):
        t += start
        if t >= cycles:
            continue
        if port == "ar":
            flags[t] |= F["ar"] | (F["ar_pad"] if a[0] is None else 0)
            if a[0] is not None:
                num(t, 2, a[0])
            r[t, 4] = a[1] & 0xFF
        elif port == "it":
            assert not flags[t] & F["it"], "two requests on the weight port"
            flags[t] |= F["it"] | (F["it_par"] if a[0] else 0)
            num(t, 6, a[1])
            if a[0] == 0:
                r[t, 5] = MODE[a[2]]
                flags[t] |= F["it_first"] * a[3] | F["it_last"] * a[4]
            else:
                flags[t + RD] |= F["par"] | (F["par_we"] if a[0] == 1 else 0)
                if a[0] == 2:                   # a setting, not a parameter
                    r[t + RD, 62:70] = a[2]
        elif port == "pr":
            flags[t] |= F["pr"]
            num(t, 8, a[0])
            if a[1]:                            # asked for by the post-processing, one cycle before
                flags[t - 1] |= F["sr"]
        elif port == "pw":
            flags[t] |= F["pw"]
            num(t, 10, a[0])
            r[t, 22:30] = a[1].astype(np.int8).view(np.uint8)
        elif port == "h":
            we, sel, addr, data, done = a
            assert not flags[t] & F["h"], "two DMA requests in one cycle"
            flags[t] |= F["h"] | F["h_we"] * we | F["h_sel"] * sel
            num(t, 12, addr)
            if we:
                r[t, 14:22] = data.astype(np.uint8)
            elif done + start + RD < cycles:
                flags[done + start + RD] |= F["h_rv"]
                r[done + start + RD, 30:38] = data.astype(np.uint8)
        elif port == "cfg":
            cfg_from = t
            r[t:, 38:58] = cfg_bytes({**a[0], "pool": int(a[0]["kind"] == m.POOL)})
        elif port == "layer_end":
            flags[cfg_from:t + 1] |= F["cfg"]
            layer_end = t
        else:                                   # one of the messages
            flags[t] |= F[port]
    if levels:
        levels(flags, r, start)
    else:
        flags[layer_end:] &= ~F["run"]               # the trace ends here, no other image
    r[:, 0], r[:, 1], r[:, 58], r[:, 59] = (flags >> s & 0xFF for s in (0, 8, 16, 24))
    return r


def resnet8(seed, rng):
    from check_official import build, images, load, FILE, run_graph
    tensors, ops, _, _ = load(FILE)
    layers, results = build(tensors, ops)
    img = images()[seed % 8]
    v = run_graph(tensors, ops, img)
    sim = m.Sim(layers)
    sim.trace = []
    end, = sim.run_images([img], [[v[t] for t in results]])
    print(f"resnet8, image {seed % 8}: {end} cycles, result {v[results[-1]].reshape(-1).tolist()}")
    return [records([e for e in sim.trace if e[0] < sim.t], sim.t + 10, rng, 4)]


def random_layer(rng, src="a", dst="b"):
    """a random layer with data; returns (layer, input, old map, results)"""
    from check_cycles import rand_layer
    while True:
        kind, l = rand_layer(rng)
        if l.blocks * max(l.k, 22) > 4000:
            continue
        add = bool(rng.integers(2))
        q = m.QLayer(l, src, dst, add, kind, rng, bool(rng.integers(2)))
        x = rng.integers(-128, 128, (l.cin, l.h, l.w))
        old = (rng.integers(-128, 128, (l.cout, l.ho, l.wo)), float(rng.uniform(0.01, 0.1)), int(rng.integers(-128, 128)))
        try:
            want, _, _ = q.quantize(x, 0.05, int(rng.integers(-128, 128)), old)
        except AssertionError:              # the random scales make numbers larger: not supported
            continue
        return q, x, old[0], want


def layers(seed, rng, count=60):
    out, kinds = [], {}
    while len(out) < count:
        q, x, old, want = random_layer(rng)
        l, banks = q.l, rng.permutation(4)
        sim = m.Sim([q], gap=int(rng.choice([2, 3, 8])), maps={"a": int(banks[0]) * 1024, "b": int(banks[1]) * 1024})
        sim.trace, sim.sl_end = [], len(sim.slices)
        # the maps come in through the DMA port first; all output channels have a word
        load = []
        maps = [(sim.maps["a"], x)]
        if q.is_add:
            o8 = rng.integers(-128, 128, (l.ch_groups * 8, l.ho, -(-l.wo // 8) * 8))
            o8[:l.cout, :, :l.wo] = old
            maps.append((sim.maps["b"], o8))
        for base, x8 in maps:
            for i, w in enumerate(x8.reshape(-1, 8)):
                sim.act[base + i] = w
                load.append((2 * len(load), "h", 1, 0, base + i, w, None))
        sim.layer(q, 0)
        got = sim.read_map(sim.maps["b"], want.shape)
        assert np.array_equal(got, want), "the model is wrong"
        shift = 2 * len(load) + 2
        ev = load + [(t + shift, *e) for t, *e in sim.trace if t < sim.t]
        # reads through the DMA port do not occur here, so their cycle needs no shift
        ev.append((shift, "img_loaded"))        # every layer is the first one of its network
        out.append(records(ev, sim.t + shift + 6, rng, int(rng.integers(1, 5))))
        kinds[q.kind, q.is_add] = kinds.get((q.kind, q.is_add), 0) + 1
    print(f"layers {seed}: {len(kinds)} of 8 kinds, with shortcut {sum(n for (_, a), n in kinds.items() if a)} of {count}")
    return out


def pool_layer(rng, src, dst):
    from model import Layer
    h, wd = ((8, 1), (4, 2), (2, 4), (8, 2), (16, 1), (16, 2), (1, 8))[rng.integers(7)]
    c = int(rng.integers(1, min(64, m.BANK // (h * wd)) + 1))
    q = m.QLayer(Layer("pool", "pool", h, 8 * wd, c, h, 8 * wd, 1, c), src, dst, False, m.POOL, rng, False)
    q.quantize(np.zeros((c, h, 8 * wd), np.int64), 1.0, 0)
    return q


def nets(seed, rng, count=6):
    """random networks; the controller only sees the order and the cycles"""
    out, wb, stat = [], net_wb(seed), dict(layers=0, pools=0, stops=0, gap=0, param=0, slice=0, img=0)
    for i in range(count):
        n = int(rng.integers(2, 9))
        names = ["img"] + [f"m{k}" for k in range(1, n + 1)]
        qs = [pool_layer(rng, *names[k:k + 2]) if k and rng.random() < 0.25 else random_layer(rng, *names[k:k + 2])[0]
              for k in range(n)]
        banks = [int(rng.integers(4))]
        while len(banks) <= n:                  # input and output in different banks
            banks.append(int(rng.choice([b for b in range(4) if b != banks[-1]])))
        resident = wb == 10 and i % 2 == 0
        kw = dict(wb=wb, resident=resident, gap=int(rng.choice([2, 3, 8])), lat=int(rng.choice([0, 5])),
                  load2use=int(rng.integers(4, 8)), free2load=int(rng.integers(4, 8)))
        qs[int(rng.integers(1, n))].l.name = "free"             # here the next image may be loaded
        try:
            sim = m.Sim(qs, maps={a: b * 1024 for a, b in zip(names, banks)}, img_at="free", **kw)
        except AssertionError:                  # more than 10 banks
            continue
        sim.trace, imgs = [], [np.zeros((3, 32, 32), np.int64)] * 3
        sim.sl_end = 4 * len(sim.slices)
        sim.images.extend(imgs + imgs[:1])
        first = int(rng.integers(0, 9))
        for _ in range(first):
            sim.tick()
        # (what stops the controller, from, first cycle of the next layer); at the start of a
        # resident network it is run or wt_all, whichever comes last
        waits, end = [("wt_all" if resident and rng.integers(2) else "run", -9, sim.t)], None
        for img in range(3):
            for k, q in enumerate(qs):
                sim.layer(q, img * len(sim.slices) + sim.first[k], wait_img=k == 0)
                end = sim.last_pw
                if k == n - 1:
                    sim.results.append([None, []])
                    sim.res_jobs.append((sim.t, sim.maps[q.dst], q.l.cout))
                kind = ("run" if k == n - 1 else "") if rng.random() < 0.5 else "stop"
                often = 0.9 if k == n - 1 else 0.4
                hold = int(rng.integers(1, 30)) if kind and rng.random() < often and (img, k) != (2, n - 1) else 0
                for _ in range(hold):
                    sim.tick()
                waits.append((kind if hold else "", end, sim.t, k + 1))
        stat["layers"] += 3 * n
        stat["pools"] += 3 * sum(q.kind == m.POOL for q in qs)
        stat["stops"] += sum(w[0] != "" for w in waits) - 1
        for k in ("gap", "param", "slice", "img"):
            stat[k] += sim.stat["wait_" + k]

        def levels(flags, r, start):
            c = len(flags)
            flags &= ~F["run"]
            flags |= F["run"] * rng.integers(0, 2, c) | F["stop_en"] * rng.integers(0, 2, c) | F["resume"] * (rng.random(c) < 0.1)
            flags |= F["resident"] if resident else F["wt_all"] * rng.integers(0, 2, c)
            ts = [t + start for t, port, *a in sim.trace if port == "it" and a[0] == 2][::4]   # T0 of all layers
            for j, (kind, end, nxt, *lay) in enumerate(waits):
                e, nxt = end + start, nxt + start
                if lay:                         # the comparison with stop_layer is in cycle e
                    flags[e] &= ~F["stop_en"]
                    r[e, 60] = rng.integers(0, 128)
                    if kind == "stop":
                        flags[e] |= F["stop_en"]
                        r[e, 60] = lay[0]
                        flags[e + 1:nxt - 1] = flags[e + 1:nxt - 1] & ~F["resume"] | F["stopped"]
                        flags[nxt - 2] |= F["resume"]
                    elif rng.integers(2):       # on, but for another layer
                        flags[e] |= F["stop_en"]
                        r[e, 60] = (lay[0] + rng.integers(1, 127)) % 128
                if j < len(ts) and (not lay or lay[0] == n):    # the start of an image needs run
                    flags[max(e + 1, 0):ts[j]] |= F["run"]
                    if kind == "run":
                        flags[max(e + 1, 0):nxt - 1] &= ~F["run"]
            if resident:                        # all weights are there when the first image starts
                flags[ts[0] - 1:] |= F["wt_all"]
        cut = sim.last_pw + 2                   # the run ends with the last result
        out.append(records([e for e in sim.trace if e[0] < cut], cut + 2 + 3, rng, 3, levels))
    print(f"nets {seed}: WB {wb}, {len(out)} networks, {stat}")
    return out


def cuts(seed, rng):
    out = []
    for r in nets(seed, rng):
        for _ in range(6):
            out.append(r[:int(rng.integers(20, min(len(r), 3000)))])
    print(f"cuts {seed}: {len(out)} pieces")
    return [out[i] for i in rng.permutation(len(out))]


def main():
    kind, seed, path = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    rng = np.random.default_rng(100 + seed)
    r = np.concatenate({"resnet8": resnet8, "layers": layers, "nets": nets, "cuts": cuts}[kind](seed, rng))
    broken = sys.argv[4] if len(sys.argv) > 4 else ""
    if broken == "lost_pixels":
        h = np.flatnonzero(r[:, 1] & F["h"] >> 8)
        r[h[200], 1] &= ~(F["h"] >> 8) & 0xFF
    elif broken == "late_parameters":
        par = r[:, 1] & F["par_we"] >> 8
        r[:, 1] = r[:, 1] ^ par | np.roll(par, 1)
    else:
        assert not broken
    r[:, ::-1].tofile(path)


if __name__ == "__main__":
    main()
