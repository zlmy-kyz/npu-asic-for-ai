"""The official INT8 ResNet-8 (npu_v0/model) against the spec draft.

1. Do its numbers fit: right shifts only, 32-bit sums for every possible image,
   zero points, activation ranges, scales of the pooling?
2. The graph of the file is evaluated operator by operator with tflite_ref.py;
   the cycle model (npu_model.py) must give the same map after every layer.
3. Variants that are broken on purpose must be caught.
4. Which wrong bits of a multiplier does a whole image show? The lower ones do
   not; inputs built next to a rounding boundary show all of them.
5. How often would other roundings give another number?

Usage: python check_official.py        about 15 s, 8 processes
"""
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

import npu_model as m
import tflite_ref as ref
from check_timing import FLOW
from model import Layer, resnet8
from tflite_file import load

FILE = Path(__file__).resolve().parents[1] / "model" / "pretrainedResnet_quant.tflite"
# layer of the hardware: (convolution, addition) as positions in the operator list
OPS = {"conv1": (0, None), "s1_a": (1, None), "s1_b": (2, 3), "s2_a": (4, None), "s2_1x1": (6, None), "s2_b": (5, 7),
       "s3_a": (8, None), "s3_1x1": (10, None), "s3_b": (9, 11), "pool": (12, None), "fc": (14, None)}
RELU, NONE = 1, 0


def one(t):
    """scale and zero point of a tensor with one of each"""
    assert len(t["scale"]) == 1
    return float(t["scale"][0]), int(t["zp"][0])


def limits(act, zp):
    assert act in (RELU, NONE)
    return (max(-128, zp) if act == RELU else -128), 127


def weights(tensors, op):
    w = tensors[op["inputs"][1]]
    d = w["data"].astype(np.int64)
    assert w["dtype"] == np.int8 and not w["zp"].any() and w["axis"] == 0
    if op["op"] == "FULLY_CONNECTED":
        d = d[:, None, None, :]
    return d.transpose(0, 3, 1, 2)                          # (cout, cin, kh, kw)


def multipliers(tensors, op, cout):
    si, so = one(tensors[op["inputs"][0]])[0], one(tensors[op["outputs"][0]])[0]
    sw = np.broadcast_to(tensors[op["inputs"][1]]["scale"], cout)
    p = [ref.quantize_multiplier(si * float(s) / so) for s in sw]
    return [a for a, _ in p], [b for _, b in p]


def run_graph(tensors, ops, img):
    """all maps, by tensor number; the operators in the order of the file"""
    v = {0: img}
    for op in ops[:-1]:                                     # not the softmax
        i, o = op["inputs"], op["outputs"][0]
        zo = one(tensors[o])[1]
        if op["op"] in ("CONV_2D", "FULLY_CONNECTED"):
            w = weights(tensors, op)
            b = tensors[i[2]]["data"].astype(np.int64)
            assert op["op"] != "CONV_2D" or (op["padding"], op["dil_w"], op["dil_h"]) == (0, 1, 1)
            v[o] = ref.conv(v[i[0]], w, b, one(tensors[i[0]])[1], op.get("stride_w", 1),
                            *multipliers(tensors, op, len(w)), zo, *limits(op["act"], zo))
        elif op["op"] == "ADD":
            (s1, z1), (s2, z2) = one(tensors[i[0]]), one(tensors[i[1]])
            v[o] = ref.add(v[i[0]], v[i[1]], z1, z2, ref.add_params(s1, s2, one(tensors[o])[0]), zo,
                           *limits(op["act"], zo))
        elif op["op"] == "AVERAGE_POOL_2D":
            assert v[i[0]].shape[1:] == (op["kh"], op["kw"]) and one(tensors[i[0]]) == one(tensors[o])
            v[o] = ref.average_pool(v[i[0]]).reshape(-1, 1, 1)
        else:
            assert op["op"] == "RESHAPE" and v[i[0]].shape[1:] == (1, 1)
            v[o] = v[i[0]]
    return v


def build(tensors, ops):
    """layers for the cycle model; returns (layers, tensor number of every result)"""
    layers, results, where = [], [], {"img": 0}
    geo = {l.name: l for l in resnet8()}
    geo["pool"] = Layer("pool", "pool", 8, 8, 64, 8, 8, 1, 64)
    flow = {**FLOW, "pool": ("x3", "v", 0)}
    kinds = {(3, 1): m.K33S1, (3, 2): m.K33S2, (1, 1): m.K11S1, (1, 2): m.K11S2}
    for name, (nc, na) in OPS.items():
        l, op, (src, dst, add) = geo[name], ops[nc], flow[name]
        tin = op["inputs"][0]
        assert where[src] in (tin, tin - 1 if name == "fc" else tin), name      # fc: a reshape in between
        q = m.QLayer(l, src, dst, add, m.POOL if name == "pool" else kinds[l.kw, l.stride], None, op["act"] == RELU)
        q.zp_in, out = one(tensors[tin])[1], op["outputs"][0]
        if name != "pool":
            q.w = weights(tensors, op)
            assert q.w.shape == (l.cout, l.cin, l.kh, l.kw) and op.get("stride_w", 1) == op.get("stride_h", 1) == l.stride
            q.bias = tensors[op["inputs"][2]]["data"].astype(np.int64)
            q.mult, q.shift = multipliers(tensors, op, l.cout)
            s_y, q.zp_out = one(tensors[out])
            q.lo, q.hi = limits(op["act"], q.zp_out)
        if add:
            a = ops[na]
            assert a["op"] == "ADD" and a["inputs"] == [where[dst], out], name  # the old map comes first
            s_o, q.zp_old = one(tensors[where[dst]])
            out = a["outputs"][0]
            s_sum, q.zp_sum = one(tensors[out])
            assert limits(a["act"], q.zp_sum) == (-128, 127)
            q.add_p, q.old_big = ref.add_params(s_o, s_y, s_sum), s_o >= s_y
        where[dst] = out
        layers.append(q)
        results.append(out)
    return layers, results


def images(n=8):
    """no real photos here: noise, flat and extreme images, smooth coloured shapes"""
    rng = np.random.default_rng(7)
    y, x = np.mgrid[0:32, 0:32] / 32
    out = [rng.integers(-128, 128, (3, 32, 32)), np.full((3, 32, 32), -128), np.full((3, 32, 32), 127),
           np.where((np.indices((3, 32, 32)).sum(0) & 1) > 0, 127, -128)]
    while len(out) < n:
        f, p, a = rng.uniform(1, 12, (3, 2)), rng.uniform(0, 6.3, 3), rng.uniform(30, 127, 3)
        out.append(np.stack([np.clip(np.rint(a[c] * np.sin(f[c, 0] * x + f[c, 1] * y + p[c]) + rng.normal(0, 6, x.shape)),
                                     -128, 127) for c in range(3)]).astype(np.int64))
    return out


BROKEN = {
    "zero point of the input not in the bias": lambda q: setattr(q[1], "bias", q[1].bias + q[1].zp_in * q[1].w.sum((1, 2, 3))),
    "one shift too small by one": lambda q: q[7].shift.__setitem__(40, q[7].shift[40] + 1),
    # lower bits hardly ever show in a whole image, see low_bits()
    "one multiplier wrong in bit 24": lambda q: q[4].mult.__setitem__(9, q[4].mult[9] ^ 1 << 24),
    "s3_b: old_big the wrong way round": lambda q: setattr(q[8], "old_big", not q[8].old_big),
    "s2_b: zero point of the old map 0": lambda q: setattr(q[5], "zp_old", 0),
    "fc: channels 0 and 1 swapped": lambda q: setattr(q[10], "w", q[10].w[[1, 0, *range(2, 10)]]),
}


def job(a):
    name, imgs, bug, kw = a
    tensors, ops, _, _ = load(FILE)
    layers, results = build(tensors, ops)
    if bug:
        BROKEN[bug](layers)
        for q in layers:        # settings() insists on the exact 0.5, which the swapped flag breaks
            if q.is_add and bug.startswith("s3_b") and q.l.name == "s3_b":
                q.add_p = (q.add_p[1], q.add_p[0], q.add_p[2])
    want = []
    for x in imgs:
        v = run_graph(tensors, ops, x)
        want.append([v[r] for r in results])
    try:
        sim = m.Sim(layers, **kw)
        ends = sim.run_images(imgs, want)
    except (m.Err, AssertionError) as e:
        return name, bug, f"{type(e).__name__} {e}", None
    return name, bug, None, (ends[-1] - ends[-2], sim.stream_words, sim.payload_words, sim.stat)


def low_bits(layers, xs):
    """returns {bit: (results changed in 8 images, share of the built cases that change)}"""
    q, out = layers[4], {}
    good = [q.expect(x) for x in xs]
    # built cases: large shift, x next to the input where the result steps from y to y + 1:
    # x * m = ((y + 1/2) * 2^e - 1/2) * 2^31, because hi is rounded first
    rng = np.random.default_rng(3)
    e, cases = 23, []
    for y in range(-127, 127):
        for mult in rng.integers(3 << 29, 1 << 31, 20).tolist():
            edge = (((2 * y + 1) << (e - 1)) * 2 - 1) << 30
            cases += [(edge // mult + d, mult) for d in (0, 1)]
    x, mu = np.array(cases, np.int64).T
    assert np.abs(x).max() < 2**31
    base = m.hw_mbqm(x, mu, e)
    assert (base == [int(ref.mbqm(a[None], int(b), -e)[0]) for a, b in zip(x, mu)]).all()
    for bit in (0, 4, 8, 12, 16, 20, 24):
        keep = q.mult[9]
        q.mult[9] ^= 1 << bit
        seen = sum(int((q.expect(v) != g).sum()) for v, g in zip(xs, good))
        q.mult[9] = keep
        out[bit] = seen, float((m.hw_mbqm(x, mu ^ 1 << bit, e) != base).mean())
    return out


def single(x, mult, shift):
    """one rounding only, as ruy does"""
    e = 31 - shift
    return (x.astype(np.int64) * mult + (1 << e - 1)) >> e


def main():
    t0, ok = time.time(), True
    tensors, ops, _, _ = load(FILE)
    layers, results = build(tensors, ops)
    print("| layer | right shift | bias with zero point, largest | x, largest possible | zero points in, out | shortcut m_in >> s_in, s_sum |")
    print("| --- | --- | --- | --- | --- | --- |")
    for q in layers:
        if q.kind == m.POOL:
            print(f"| pool | 6 | 0 | {2 * 64 * 128:,} | {q.zp_in}, {q.zp_in} | |")
            continue
        w = q.w.reshape(len(q.w), -1)
        b = q.bias - q.zp_in * w.sum(1)
        top = np.maximum(w * 127, w * -128).sum(1) + b      # over all possible inputs
        bot = np.minimum(w * 127, w * -128).sum(1) + b
        peak = max(top.max(), -bot.min())
        acc = np.abs(w).sum(1).max() * 128
        sh = [-s for s in q.shift]
        fine = min(sh) >= 0 and max(sh) <= 31 and peak < 2**31 and np.abs(b).max() < 2**31 and acc < 2**31
        add = ""
        if q.is_add:
            small = q.add_p[1] if q.old_big else q.add_p[0]
            add = f"{small[0] / 2**31:.4f} >> {-small[1]}, {-q.add_p[2][1]}, {'old' if q.old_big else 'new'} is larger"
            fine &= 0 <= -small[1] <= 31 and 0 <= -q.add_p[2][1] <= 31
        ok &= fine
        print(f"| {q.l.name} | {min(sh)} to {max(sh)} | {np.abs(b).max():,} | {peak:,} | {q.zp_in}, {q.zp_out} | {add} |"
              + ("" if fine else " DOES NOT FIT"))
    n_w = sum(q.w.size for q in layers if q.kind != m.POOL)
    print(f"weights {n_w:,}, -128 occurs {sum(int((q.w == -128).sum()) for q in layers if q.kind != m.POOL)} times, "
          f"channels with all weights 0: {sum(int((~q.w.any((1, 2, 3))).sum()) for q in layers if q.kind != m.POOL)}")

    imgs = images()
    jobs = [(f"images {i} and {i + 1}", imgs[i:i + 2], None, {}) for i in range(0, 8, 2)]
    jobs += [("weights all on chip", imgs[4:6], None, dict(wb=10, resident=True)),
             ("30 cycles in front of each burst", imgs[4:6], None, dict(lat=30))]
    jobs += [("", imgs[4:6], b, {}) for b in BROKEN]
    with Pool(8) as p:
        res = p.map(job, jobs, chunksize=1)
    for name, bug, err, r in res:
        if bug:
            ok &= err is not None
            print(f"broken on purpose ({bug}): {'caught, ' + err if err else 'MISSED'}")
        else:
            ok &= err is None
            print(f"{name}: {'WRONG ' + err if err else f'all 11 layers identical, {r[0]:,} cycles, stream {r[1]:,} words, on chip {r[2]:,}'}")

    low = low_bits(layers, [run_graph(tensors, ops, x)[ops[OPS["s2_1x1"][0]]["inputs"][0]] for x in imgs])
    ok &= all(b > 0.1 for _, b in low.values())
    print("one wrong multiplier bit, results changed in 8 images / share of the built cases: "
          + ", ".join(f"bit {k}: {a} / {b:.0%}" for k, (a, b) in low.items()))

    # other roundings: every layer gets the right input, so nothing accumulates
    diff = {q.l.name: [0, 0] for q in layers}
    real, cls = ref.mbqm, []
    for x in imgs:
        good = run_graph(tensors, ops, x)
        for q, r in zip(layers, results):
            if q.kind == m.POOL:
                continue
            src = {**{0: x}, **good}[ops[OPS[q.l.name][0]]["inputs"][0]]
            old = good[ops[OPS[q.l.name][1]]["inputs"][0]] if q.is_add else None
            ref.mbqm = single
            y = q.expect(src, old)
            ref.mbqm = real
            diff[q.l.name][0] += int((y != good[r]).sum())
            diff[q.l.name][1] += y.size
        ref.mbqm = single
        other = run_graph(tensors, ops, x)[results[-1]]
        ref.mbqm = real
        cls.append((int(good[results[-1]].argmax()), int(other.argmax()), int(np.abs(other - good[results[-1]]).max())))
    print("rounding once instead of twice, results that differ: "
          + ", ".join(f"{k} {a / b:.3%}" for k, (a, b) in diff.items() if b))
    print("winning class (twice, once) and largest difference of the 10 numbers, whole network:", cls)
    print(("PASS" if ok else "FAIL") + f"  {time.time() - t0:.0f} s")
    return not ok


if __name__ == "__main__":
    sys.exit(main())
