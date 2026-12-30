"""INT8 reference kernels of TFLite in numpy, used as the expected values.

Written from the sources (tensorflow/lite/kernels/internal): common.cc and
gemmlowp fixedpoint.h (double rounding), quantization_util.cc,
reference/integer_ops/{conv,add,pooling}.h, kernels/add.cc (Prepare).
check_rounding.cpp runs the same rounding functions in C++.

Nothing here knows about tiling, slices or the hardware.
"""
import math
import numpy as np

I32 = np.iinfo(np.int32)


def quantize_multiplier(real):
    """real multiplier -> (31-bit multiplier, shift); shift < 0 is a right shift"""
    if real == 0:
        return 0, 0
    q, shift = math.frexp(real)
    m = int(math.floor(q * 2**31 + 0.5))      # TfLiteRound, q > 0
    if m == 2**31:
        m, shift = m // 2, shift + 1
    if shift < -31:
        m, shift = 0, 0
    return m, shift


def srdhm(a, b):
    """SaturatingRoundingDoublingHighMul; b >= 0, so it never saturates"""
    n = a.astype(np.int64) * b
    n = n + np.where(n >= 0, 1 << 30, 1 - (1 << 30))
    return np.sign(n) * (np.abs(n) >> 31)     # C++ division truncates


def rounding_divide_by_pot(x, e):
    mask = (1 << e) - 1
    return (x >> e) + ((x & mask) > (mask >> 1) + (x < 0))


def mbqm(x, m, shift):
    """MultiplyByQuantizedMultiplier, double rounding"""
    x = x.astype(np.int64) << max(shift, 0)
    assert x.min(initial=0) >= I32.min and x.max(initial=0) <= I32.max
    return rounding_divide_by_pot(srdhm(x, m), max(-shift, 0))


def conv(x, w, bias, zp_in, stride, mult, shift, zp_out, lo, hi):
    """x (c, h, w), w (cout, cin, kh, kw), Keras 'same' padding. Terms outside
    the image are left out, as in the source."""
    cout, _, kh, kw = w.shape
    _, h, wd = x.shape
    ho, wo = -(-h // stride), -(-wd // stride)
    pt, pl = (max((o - 1) * stride + k - n, 0) // 2 for o, k, n in ((ho, kh, h), (wo, kw, wd)))
    big = np.zeros((x.shape[0], h + 2 * kh, wd + 2 * kw), np.int64)
    big[:, pt:pt + h, pl:pl + wd] = x.astype(np.int64) - zp_in
    win = np.lib.stride_tricks.sliding_window_view(big, (kh, kw), axis=(1, 2))[:, ::stride, ::stride][:, :ho, :wo]
    acc = np.einsum("chwyx,ocyx->ohw", win, w.astype(np.int64)) + np.asarray(bias)[:, None, None]
    assert acc.min() >= I32.min and acc.max() <= I32.max
    return np.stack([np.clip(mbqm(acc[c], mult[c], shift[c]) + zp_out, lo, hi) for c in range(cout)])


def add_params(s1, s2, s_out):
    """Prepare() of the ADD kernel -> (m1, sh1), (m2, sh2), (m_out, sh_out)"""
    twice = 2 * max(s1, s2)
    return (quantize_multiplier(s1 / twice), quantize_multiplier(s2 / twice),
            quantize_multiplier(twice / ((1 << 20) * s_out)))


def add(x1, x2, zp1, zp2, p, zp_out, lo, hi):
    a = mbqm((x1.astype(np.int64) - zp1) << 20, *p[0])
    b = mbqm((x2.astype(np.int64) - zp2) << 20, *p[1])
    return np.clip(mbqm(a + b, *p[2]) + zp_out, lo, hi)


def average_pool(x):
    """over the whole map, one value per channel"""
    n = x.shape[1] * x.shape[2]
    acc = x.astype(np.int64).sum((1, 2))
    return np.where(acc > 0, (acc + n // 2) // n, -((-acc + n // 2) // n))
