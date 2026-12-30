"""How far are cheaper ways of post-processing from the TFLite reference kernels?
Whole ResNet-8 with random weights (npu_model.resnet8_q), every layer gets the
right input, so the differences of single layers do not add up here."""
import numpy as np

import npu_model as m
import tflite_ref as ref


def show(name, a, b):
    d = np.abs(a - b)
    print(f"| {name} | {100 * (d > 0).mean():.2f}% | {d.max()} |")


rng = np.random.default_rng(3)
layers = m.resnet8_q(rng)
img = rng.integers(-128, 128, (3, 32, 32))
t = {"img": (img, 1.0)}
print("| layer and shortcut to the official result | results that differ | largest difference |\n| --- | --- | --- |")
single = lambda x, mu, sh: (x * mu + (1 << 30 - sh)) >> (31 - sh)      # ruy, TFLITE_SINGLE_ROUNDING
for q in layers:
    x = t[q.src][0]
    want = q.expect(x, t[q.dst][0] if q.is_add else None)
    if q.kind == m.POOL:
        show("pool: (sum + 32) >> 6", (x.sum((1, 2)) + 32 >> 6).reshape(want.shape), want)
        # every map with random data would hide the ties: all sums are in check_rounding.cpp
    else:
        one = [1 << 30] * q.l.cout, [1] * q.l.cout
        acc = ref.conv(x, q.w, q.bias, q.zp_in, q.l.stride, *one, 0, -2**31, 2**31 - 1)
        y = q.conv(x)
        ys = np.stack([np.clip(single(acc[c], q.mult[c], q.shift[c]) + q.zp_out, q.lo, q.hi) for c in range(q.l.cout)])
        show(f"{q.l.name}: one rounding instead of two", ys, y)
        if q.is_add:
            # one step: the old data is scaled into the 32-bit sum of the channel, then one requantization
            old = t[q.dst][0].astype(np.int64) - q.zp_old
            (mo, so), (my, sy), (ms, ss) = q.add_p
            r_old, r_y, r_s = mo * 2.0**(so - 31), my * 2.0**(sy - 31), ms * 2.0**(ss - 31) * 2**20
            out = []
            for c in range(q.l.cout):
                conv = q.mult[c] * 2.0**(q.shift[c] - 31)              # 32-bit sum -> steps of y
                k = int(round(r_old / r_y / conv))                     # one step of the old data in the 32-bit sum
                mu, sh = ref.quantize_multiplier(conv * r_y * r_s)
                out.append(np.clip(ref.mbqm(acc[c] + old[c] * k, mu, sh) + q.zp_sum, -128, 127))
            show(f"{q.l.name}: shortcut added in one step", np.stack(out), want)
    t[q.dst] = (want, None)
