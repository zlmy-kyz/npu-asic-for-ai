"""Turns the official INT8 ResNet-8 (.tflite) into what the NPU reads.

Usage: python convert.py MODEL.tflite OUTDIR [--images FILE]

Runs on the PC, once per model. Everything the hardware does not support is
refused here, and then no file is written. Formats: see tools/说明.md and the spec
(控制后处理DMA规格v0.md, "片外的权重怎么排").

  weights.bin   the weight stream, 64-bit words, for an address that is a multiple of 128
  layers.json   per layer: settings, where the result is, shape, scale; for tests and debugging
with --images (3072 bytes per image, or 3073 with a label in front, as in CIFAR-10):
  images.bin    the images as the NPU wants them, 3072 bytes each
  expect.bin    the right result of every layer, in the layout of the buffer
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "calc"))
import tflite_ref as ref                                       # noqa: E402
from tflite_file import load                                   # noqa: E402

N, BANK, BANKS, WMAX = 8, 1024, 4, 10                          # array size, words per SRAM, activation and weight SRAMs
MAGIC, PARW, CFGW = 0xA5, 9, 4
KINDS = {(3, 1): 0, (3, 2): 1, (1, 1): 2, (1, 2): 3}           # window, stride
POOL = 4
IMG_WORDS = 384

# How ResNet-8 runs: name, operator with the weights, addition, map read, map written.
# The numbers are positions in the operator list of the file. The order differs from
# the file in stage 2 and 3: the 1x1 layer comes before the layer that adds its result.
PLAN = [("conv1", 0, None, "img", "x1"),
        ("s1_a", 1, None, "x1", "y1"), ("s1_b", 2, 3, "y1", "x1"),
        ("s2_a", 4, None, "x1", "y2"), ("s2_1x1", 6, None, "x1", "x2"), ("s2_b", 5, 7, "y2", "x2"),
        ("s3_a", 8, None, "x2", "y3"), ("s3_1x1", 10, None, "x2", "x3"), ("s3_b", 9, 11, "y3", "x3"),
        ("pool", 12, None, "x3", "v"), ("fc", 14, None, "v", "out")]
FILE_ORDER = ["CONV_2D"] * 3 + ["ADD"] + ["CONV_2D"] * 3 + ["ADD"] + ["CONV_2D"] * 3 + \
             ["ADD", "AVERAGE_POOL_2D", "RESHAPE", "FULLY_CONNECTED", "SOFTMAX"]
ADDR = {"img": 2048, "x1": 0, "y1": 2048, "y2": 2048, "x2": 3072, "y3": 0, "x3": 1024, "v": 3072, "out": 3056}
IMG_FREE = "s3_a"                                              # from this layer on the next image may be loaded

FIELDS = [      # word, lowest bit, bits: the 4 setting words of a layer
    ("kind", 0, 0, 3), ("add", 0, 3, 1), ("old_big", 0, 4, 1), ("img_free", 0, 5, 1), ("last", 0, 6, 1),
    ("h", 0, 8, 8), ("wd", 0, 16, 6), ("cin", 0, 22, 10), ("k", 0, 32, 10), ("slices", 0, 42, 7),
    ("s_in", 0, 49, 5), ("s_sum", 0, 54, 5),
    ("ch_step", 1, 0, 12), ("out_step", 1, 12, 12), ("rbase", 1, 24, 12), ("wbase", 1, 36, 12), ("pad", 1, 48, 8),
    ("zp_out", 2, 0, 8), ("lo", 2, 8, 8), ("hi", 2, 16, 8), ("zp_old", 2, 24, 8), ("zp_sum", 2, 32, 8),
    ("sum_lo", 2, 40, 8), ("sum_hi", 2, 48, 8),
    ("m_in", 3, 0, 32), ("m_sum", 3, 32, 32)]
SIGNED = {"pad", "zp_out", "lo", "hi", "zp_old", "zp_sum", "sum_lo", "sum_hi"}


class Unsupported(Exception):
    """the NPU cannot run this model"""


def need(ok, where, what):
    if not ok:
        raise Unsupported(f"{where}: {what}")


# ------------------------------------------------------------------ read and check one layer
def scale_zp(t, where):
    need(len(t["scale"]) == 1 and len(t["zp"]) == 1, where, "needs one scale and one zero point per map")
    need(t["scale"][0] > 0, where, "scale is not positive")
    need(-128 <= t["zp"][0] <= 127, where, f"zero point {t['zp'][0]} does not fit in 8 bits")
    return ref.one(t)


def activation(act, zp, where):
    need(act in (ref.NONE, ref.RELU), where, f"activation function number {act}, only none and ReLU are known")
    return ref.limits(act, zp)


def right_shift(shift, where):
    """the file format counts left shifts"""
    need(shift <= 0, where, f"the scaling makes numbers larger (left shift {shift})")
    return -shift                                               # quantize_multiplier() never gives more than 31


def read_layer(tensors, ops, step, maps):
    """one entry of PLAN -> settings, weights, bias, multipliers, shifts; maps: map -> tensor number"""
    name, n_op, n_add, src, dst = step
    op = ops[n_op]
    tin, tout = tensors[op["inputs"][0]], tensors[op["outputs"][0]]
    need(op["inputs"][0] == maps[src], name, "reads another map than planned")
    need(tin["dtype"] == np.int8 and tout["dtype"] == np.int8, name, "input and output must be int8")
    (_, zp_in), (_, zp_out) = scale_zp(tin, name), scale_zp(tout, name)
    lo, hi = activation(op["act"], zp_out, name)
    h, w, cin = tin["shape"][1:] if len(tin["shape"]) == 4 else (1, 1, tin["shape"][-1])
    wd = -(-w // N)
    c = dict(add=0, h=h, wd=wd, cin=cin, ch_step=h * wd, rbase=ADDR[src], wbase=ADDR[dst], img_free=name == IMG_FREE)
    out = dict(name=name, c=c, tensor=op["outputs"][0], cin=cin)

    if op["op"] == "AVERAGE_POOL_2D":
        need((op["kh"], op["kw"]) == (h, w), name, "only the average of the whole map")
        need(ref.one(tin) == ref.one(tout) and op["act"] == ref.NONE, name, "scale and zero point must stay the same")
        need(h * w & h * w - 1 == 0, name, "the number of pixels must be a power of two")
        need(h * wd >= 8, name, f"average of {h * w} pixels, at least 64: the parameters would come too late")
        c.update(kind=POOL, k=0, slices=1, out_step=1, lo=-128, hi=127)
        out.update(w=np.zeros((0, N), np.int8), bias=[0] * N, mult=[1 << 30] + [0] * 7,
                   shift=[(h * w).bit_length() - 1] + [0] * 7, shape=(cin, 1, 1))
    else:
        conv = op["op"] == "CONV_2D"
        tw, tb = tensors[op["inputs"][1]], tensors[op["inputs"][2]]
        need(tw["dtype"] == np.int8 and not np.any(tw["zp"]) and tw["axis"] == 0, name,
             "weights must be int8, zero point 0, scaled per output channel")
        need(len(tw["scale"]) in (1, tw["shape"][0]) and (tw["scale"] > 0).all(), name, "bad scales of the weights")
        need(tb["dtype"] == np.int32 and len(tb["data"]) and not np.any(tb["zp"]), name, "needs a 32-bit bias")
        weight = ref.weights(tensors, op)
        cout, cin_w, kh, kw = weight.shape
        need(cin_w == cin, name, "weights and input have different numbers of channels")
        stride = op["stride_w"] if conv else 1
        if conv:
            need(op["stride_h"] == stride, name, "different strides in the two directions")
            need((op["dil_w"], op["dil_h"]) == (1, 1), name, "dilation")
            need(op["padding"] == 0, name, "only 'same' padding")
        need(kh == kw and (kw, stride) in KINDS, name, f"window {kh}x{kw} with stride {stride}")
        if stride == 2:
            need(h % 2 == 0 and w % 16 == 0, name, "stride 2 needs an even height and a multiple of 16 as width")
        ho, wo = -(-h // stride), -(-w // stride)
        need(tout["shape"][1:] in ([ho, wo, cout], [cout]), name, "output has an unexpected shape")
        k = cin * kh * kw
        need(k <= BANK - CFGW - PARW, name, f"K = {k} is more than {BANK - CFGW - PARW}")
        mult, shift = ref.multipliers(tensors, op, cout)
        shift = [right_shift(s, name) for s in shift]
        flat = weight.reshape(cout, -1)
        # the array multiplies the pixel itself, not pixel - zero point
        bias = tb["data"].astype(np.int64) - zp_in * flat.sum(1)
        need(np.abs(bias).max() < 2**31, name, "bias does not fit in 32 bits")
        top = np.maximum(flat * 127, flat * -128).sum(1)        # over all possible images
        bot = np.minimum(flat * 127, flat * -128).sum(1)
        need(max(top.max(), -bot.min(), (top + bias).max(), -(bot + bias).min()) < 2**31, name,
             "the sum can leave 32 bits")
        slices = -(-cout // N)
        full = np.zeros((slices * N, k), np.int8)
        full[:cout] = flat
        fill = [0] * (slices * N - cout)
        c.update(kind=KINDS[kw, stride], k=k, slices=slices, out_step=ho * -(-wo // N), pad=zp_in,
                 zp_out=zp_out, lo=lo, hi=hi)
        out.update(w=full.reshape(slices, N, k).transpose(0, 2, 1).reshape(-1, N), bias=bias.tolist() + fill,
                   mult=mult + fill, shift=shift + fill, shape=(cout, ho, wo))

    if n_add is not None:
        a = ops[n_add]
        told, tsum = tensors[a["inputs"][0]], tensors[a["outputs"][0]]
        need(a["inputs"] == [maps[dst], out["tensor"]], name, "the addition has other inputs than planned")
        need(told["shape"] == tout["shape"] == tsum["shape"], name, "the addition needs maps of the same shape")
        (s_o, zp_old), (s_y, _), (s_sum, zp_sum) = scale_zp(told, name), scale_zp(tout, name), scale_zp(tsum, name)
        p_old, p_new, p_sum = ref.add_params(s_o, s_y, s_sum)
        old_big = s_o >= s_y
        big, small = (p_old, p_new) if old_big else (p_new, p_old)
        need(big == (1 << 30, 0), name, "the larger scale must give exactly one half")
        sum_lo, sum_hi = activation(a["act"], zp_sum, name)
        c.update(add=1, old_big=old_big, zp_old=zp_old, zp_sum=zp_sum, sum_lo=sum_lo, sum_hi=sum_hi, m_in=small[0],
                 s_in=right_shift(small[1], name), m_sum=p_sum[0], s_sum=right_shift(p_sum[1], name))
        out["tensor"] = a["outputs"][0]
    need(1 <= h <= 255, name, f"height {h}")
    need(w == 1 or w % N == 0 and w <= 504, name, f"width {w}")
    maps[dst] = out["tensor"]
    out["scale"], out["zp"] = ref.one(tensors[out["tensor"]])
    return out


# ------------------------------------------------------------------ do the maps get in each other's way?
def words(shape):
    c, h, w = shape
    return -(-c // N) * N * h * -(-w // N)


def check_maps(layers):
    """owner[a]: which map lies in word a of the activation buffer"""
    owner = np.full(BANKS * BANK, "", object)
    owner[ADDR["img"]:ADDR["img"] + IMG_WORDS] = "img"
    free = False
    for (name, _, n_add, src, dst), l in zip(PLAN, layers):
        c = l["c"]
        n_in, n_out = c["cin"] * c["ch_step"], words(l["shape"]) if l["c"]["kind"] != POOL else l["shape"][0]
        r, w = range(ADDR[src], ADDR[src] + n_in), range(ADDR[dst], ADDR[dst] + n_out)
        need(r.stop <= len(owner) and w.stop <= len(owner), name, "a map does not fit in the activation buffer")
        need((owner[r] == src).all(), name, f"map {src} is already overwritten")
        need(n_add is None or (owner[w] == dst).all(), name, f"map {dst} is already overwritten")
        need(r[-1] // BANK < w[0] // BANK or w[-1] // BANK < r[0] // BANK, name, "input and output in the same SRAM")
        free |= bool(c["img_free"])
        img = range(ADDR["img"], ADDR["img"] + IMG_WORDS)
        need(not free or all(x.stop <= img.start or x.start >= img.stop for x in (r, w)), name,
             "uses the place of the next image")
        owner[w] = dst
    need(free, "maps", "the place of the image is never free")


# ------------------------------------------------------------------ write
def pack(c, where):
    out = [0] * CFGW
    for name, i, lsb, bits in FIELDS:
        v = int(c.get(name, 0))
        low, high = (-(1 << bits - 1), 1 << bits - 1) if name in SIGNED else (0, 1 << bits)
        need(low <= v < high, where, f"{name} = {v} does not fit in {bits} bits")
        out[i] |= (v & (1 << bits) - 1) << lsb
    return np.array(out, "<u8")


def slices_of(l):
    """64-bit words of every slice, without the header"""
    k, out = l["c"]["k"], []
    for g in range(l["c"]["slices"]):
        ch = slice(g * N, g * N + N)
        out.append(np.concatenate((
            pack(l["c"], l["name"]) if g == 0 else np.zeros(0, "<u8"),
            np.ascontiguousarray(l["w"][g * k:g * k + k]).reshape(-1).view("<u8"),
            np.array(l["bias"][ch], "<i4").view("<u8"), np.array(l["mult"][ch], "<i4").view("<u8"),
            np.array(l["shift"][ch], "u1").view("<u8"))))
        need(len(out[-1]) <= BANK, l["name"], "a slice does not fit in one weight SRAM")
    return out


def convert(tensors, ops, inputs=(0,)):
    """returns (weight stream as bytes, description for layers.json)"""
    need([o["op"] for o in ops] == FILE_ORDER, "model", "not the operators of ResNet-8")
    t_img = tensors[inputs[0]]
    need(t_img["shape"] == [1, 32, 32, 3] and ref.one(t_img) == (1.0, -128), "model",
         "input must be a 32x32 colour image, stored as pixel - 128")
    maps, layers = {"img": inputs[0]}, []
    for step in PLAN:
        if step[0] == "fc":                                     # the reshape in front of it moves nothing
            r = ops[step[1] - 1]
            need(r["inputs"][0] == maps["v"] and tensors[maps["v"]]["shape"][1:3] == [1, 1]
                 and ref.one(tensors[r["outputs"][0]]) == ref.one(tensors[maps["v"]]), "fc", "unexpected reshape")
            maps["v"] = r["outputs"][0]
        layers.append(read_layer(tensors, ops, step, maps))
    layers[-1]["c"]["last"] = 1
    check_maps(layers)

    stream, desc, offset, first = [], [], 0, 0
    for n, l in enumerate(layers):
        s = slices_of(l)
        for i, p in enumerate(s):
            final = n == len(layers) - 1 and i == len(s) - 1
            stream += [np.array([len(p) | final << 11 | MAGIC << 56], "<u8"), p]
        size = words(l["shape"]) if l["c"]["kind"] != POOL else l["shape"][0]
        cout, ho, wo = l["shape"]
        desc.append(dict(n=n + 1, name=l["name"], tensor=l["tensor"], first_slice=first, slices=len(s),
                         address=l["c"]["wbase"], words=size, channels=cout, height=ho, words_per_row=-(-wo // N),
                         valid_bytes=min(wo, N), expect_offset=offset, scale=l["scale"], zero_point=l["zp"],
                         settings={f[0]: int(l["c"].get(f[0], 0)) for f in FIELDS}))
        offset, first = offset + size * N, first + len(s)
    stream = np.concatenate(stream)
    resident = len(stream) - first
    need(resident <= WMAX * BANK, "model", "weights do not fit on chip with WB = 10")
    return stream.tobytes(), dict(words=len(stream), slices=first, words_on_chip=resident, image_address=ADDR["img"],
                                  image_words=IMG_WORDS, expect_bytes=offset, layers=desc)


# ------------------------------------------------------------------ images and expected results
def read_images(path):
    """returns (signed pixels [n, 3, 32, 32], labels or None)"""
    raw, size = np.fromfile(path, np.uint8), 3 * 32 * 32
    plain, labelled = len(raw) % size == 0, len(raw) % (size + 1) == 0
    need(len(raw) and plain != labelled, str(path), f"size must be a multiple of {size} or of {size + 1}, not of both")
    raw = raw.reshape(-1, size + labelled)
    return (raw[:, labelled * 1:].astype(np.int64) - 128).reshape(-1, 3, 32, 32), raw[:, 0] if labelled else None


def in_buffer(v, d):
    """map [channel, row, column] -> bytes in the layout of the buffer; unused bytes are 0"""
    c, h, w = v.shape
    out = np.zeros((d["words"] // d["height"] // d["words_per_row"], h, d["words_per_row"] * N), np.int8)
    out[:c, :, :w] = v
    return out.tobytes()


def expected(tensors, ops, desc, img):
    """results of all layers for one image; returns (bytes, the 10 numbers)"""
    v = ref.run_graph(tensors, ops, img)
    maps = [v[d["tensor"]] for d in desc["layers"]]
    return b"".join(in_buffer(m, d) for m, d in zip(maps, desc["layers"])), maps[-1].reshape(-1)


def main():
    ap = argparse.ArgumentParser(description="ResNet-8 .tflite -> files for the NPU")
    ap.add_argument("model"), ap.add_argument("outdir"), ap.add_argument("--images")
    a = ap.parse_args()
    try:
        tensors, ops, inputs, _ = load(a.model)
        stream, desc = convert(tensors, ops, inputs)
        images, labels = read_images(a.images) if a.images else (None, None)
    except (Unsupported, ValueError) as e:
        print(f"REFUSED, nothing written. {e}")
        return 1
    files = {"weights.bin": stream}
    if a.images:
        res = [expected(tensors, ops, desc, x) for x in images]
        files.update({"images.bin": images.astype(np.int8).tobytes(), "expect.bin": b"".join(r[0] for r in res)})
        desc["images"] = [dict(result=r[1].tolist(), best=int(r[1].argmax()),
                               **({} if labels is None else {"label": int(labels[i])})) for i, r in enumerate(res)]
    desc["sha256"] = {n: hashlib.sha256(d).hexdigest() for n, d in files.items()}     # which files belong together
    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (out / name).write_bytes(data)
        print(f"{name}: {len(data):,} bytes")
    (out / "layers.json").write_text(json.dumps(desc, indent=1), encoding="utf-8", newline="\n")
    print(f"layers.json: {len(desc['layers'])} layers, {desc['slices']} slices, {desc['words']:,} words")
    if labels is not None:
        good = sum(d["best"] == d["label"] for d in desc["images"])
        print(f"right class: {good} of {len(images)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
