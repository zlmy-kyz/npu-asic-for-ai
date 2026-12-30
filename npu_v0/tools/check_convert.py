"""Checks convert.py.

1. The file is read back with the bit table of the spec text and compared with the
   .tflite, number by number, without the code of convert.py.
2. The cycle model runs from the bytes of the file alone; every layer must be what
   expect.bin says, at the address that layers.json says.
3. The same for models with other scales and zero points, so that both directions
   of the shortcut and a real ReLU limit occur.
4. Versions of convert.py that are broken on purpose, and single wrong bits in the
   file, must be found. Models the NPU cannot run must be refused.

Usage: python check_convert.py        about 20 s, 8 processes
"""
import copy
import json
import re
import subprocess
import sys
import tempfile
import time
from multiprocessing import Pool
from pathlib import Path
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "calc")]
import convert                                                 # noqa: E402
import npu_model as m                                          # noqa: E402
from check_official import FILE, images                        # noqa: E402
from tflite_file import load                                   # noqa: E402

SPEC = HERE.parent / "控制后处理DMA规格v0.md"
# Written by hand from the two specs and the list of tensors in the file:
# kind h wd cin k slices ch_step out_step rbase wbase | tensors: input, weights, bias, output, old map, sum
GEO = {"conv1":  ((0, 32, 4, 3, 27, 2, 128, 128, 2048, 0), (0, 8, 3, 22)),
       "s1_a":   ((0, 32, 4, 16, 144, 2, 128, 128, 0, 2048), (22, 9, 4, 23)),
       "s1_b":   ((0, 32, 4, 16, 144, 2, 128, 128, 2048, 0), (23, 10, 17, 24, 22, 25)),
       "s2_a":   ((1, 32, 4, 16, 144, 4, 128, 32, 0, 2048), (25, 11, 5, 26)),
       "s2_1x1": ((3, 32, 4, 16, 16, 4, 128, 32, 0, 3072), (25, 13, 19, 28)),
       "s2_b":   ((0, 16, 2, 32, 288, 4, 32, 32, 2048, 3072), (26, 12, 18, 27, 28, 29)),
       "s3_a":   ((1, 16, 2, 32, 288, 8, 32, 8, 3072, 0), (29, 14, 6, 30)),
       "s3_1x1": ((3, 16, 2, 32, 32, 8, 32, 8, 3072, 1024), (29, 16, 21, 32)),
       "s3_b":   ((0, 8, 1, 64, 576, 8, 8, 8, 0, 1024), (30, 15, 20, 31, 32, 33)),
       "pool":   ((4, 8, 1, 64, 0, 1, 8, 1, 1024, 3072), (33, None, None, 34)),
       "fc":     ((2, 1, 1, 64, 64, 2, 1, 1, 3072, 3056), (35, 7, 1, 36))}
RELU_OUT, NEG = {22, 23, 25, 26, 29, 30, 33}, {"pad", "zp_out", "lo", "hi", "zp_old", "zp_sum", "sum_lo", "sum_hi"}


def spec_fields():
    """the bit table of the spec text -> [(name, word, lowest bit, bits)]"""
    text = SPEC.read_text(encoding="utf-8")
    text = text[text.index("### 每层的 4 个配置字"):]
    out, word = [], None
    for line in text[:text.index("没写到的位为 0")].splitlines():
        cell = [c.strip() for c in line.strip("|").split("|")]
        if len(cell) == 4 and re.match(r"\d", cell[1]):
            word = int(cell[0]) if cell[0] else word
            bits = [[int(x) for x in re.findall(r"\d+", p)] for p in cell[1].split("、")]
            names = re.findall(r"`(\w+)`", cell[2])
            assert len(bits) == len(names), line
            out += [(n, word, b[0], b[-1] - b[0] + 1) for n, b in zip(names, bits)]
    return out


SPEC_FIELDS = spec_fields()


def split(stream):
    """header by header -> list of payloads [words, 8 bytes]; None if the headers are wrong"""
    d, pos, out = np.frombuffer(stream, np.uint8).reshape(-1, 8), 0, []
    while pos < len(d):
        n = int(d[pos, 0]) | int(d[pos, 1]) << 8
        final, n = n >> 11, n & 0x7FF
        if n > 1024 or d[pos, 2:7].any() or d[pos, 7] != 0xA5 or final != (pos + 1 + n == len(d)) or pos + 1 + n > len(d):
            return None
        out.append(d[pos + 1:pos + 1 + n])
        pos += 1 + n
    return out


def file_errors(stream, tensors):
    """list of everything in the file that is not what the .tflite and the specs say"""
    err, parts = [], split(stream)
    if parts is None or len(parts) != 45:
        return ["headers"]
    num = lambda raw: int.from_bytes(raw.tobytes(), "little")               # noqa: E731
    sc, zp = (lambda t: float(tensors[t]["scale"][0])), (lambda t: int(tensors[t]["zp"][0]))
    close = lambda mult, shift, real: 1 << 30 <= mult < 1 << 31 and abs(mult - real * 2.0**(31 + shift)) < 0.501   # noqa: E731
    for name, (geo, (tin, tw, tb, tout, *more)) in GEO.items():
        kind, h, wd, cin, k, slices, *_ = geo
        p, parts = parts[:slices], parts[slices:]
        c, known = {}, [0] * 4
        for f, w, lsb, bits in SPEC_FIELDS:
            v = num(p[0][w]) >> lsb & (1 << bits) - 1
            known[w] |= (1 << bits) - 1 << lsb
            c[f] = v - (1 << bits) if f in NEG and v >> bits - 1 else v
        if any(num(p[0][w]) & ~known[w] for w in range(4)):
            err.append(f"{name}: unused bits")
        want = dict(zip(("kind", "h", "wd", "cin", "k", "slices", "ch_step", "out_step", "rbase", "wbase"), geo),
                    add=len(more) > 0, img_free=name == "s3_a", last=name == "fc", hi=127)
        if kind != 4:
            want.update(pad=zp(tin), zp_out=zp(tout), lo=zp(tout) if tout in RELU_OUT else -128)
        else:
            want.update(pad=0, zp_out=0, lo=-128)
        if more:
            old, s = more
            a, b = sc(old), sc(tout)
            want.update(old_big=a >= b, zp_old=zp(old), zp_sum=zp(s), sum_lo=zp(s), sum_hi=127)
            if not close(c["m_in"], c["s_in"], min(a, b) / max(a, b) / 2):
                err.append(f"{name}: m_in, s_in")
            if not close(c["m_sum"], c["s_sum"], 2 * max(a, b) / 2**20 / sc(s)):
                err.append(f"{name}: m_sum, s_sum")
        else:
            want.update({f: 0 for f in ("old_big", "zp_old", "zp_sum", "sum_lo", "sum_hi", "m_in", "s_in", "m_sum", "s_sum")})
        err += [f"{name}: {f} is {c[f]}, not {int(v)}" for f, v in want.items() if c[f] != v]
        for g in range(slices):
            q = p[g][4 if g == 0 else 0:]
            if len(q) != k + 9:
                err.append(f"{name}: length of slice {g}")
                continue
            for i in range(8):
                bias, mult, shift = (num(q[k + 4 * j:k + 4 * j + 4].reshape(-1)[4 * i:4 * i + 4]) for j in range(2)), None, int(q[k + 8, i])
                bias, mult = bias
                bias -= bias >> 31 << 32
                ch, where = g * 8 + i, f"{name}: channel {g * 8 + i}"
                if kind == 4:
                    good = (bias, mult, shift) == ((0, 1 << 30, 6) if i == 0 else (0, 0, 0))
                elif ch >= len(tensors[tw]["data"]):
                    good = not (q[:k, i].any() or bias or mult or shift)
                else:
                    data = tensors[tw]["data"][ch]
                    if data.ndim == 1:
                        data = data[None, None, :]
                    # item number -> input channel, then window row, then window column
                    item = [data[y, x, ci] for ci in range(cin) for y in range(data.shape[0]) for x in range(data.shape[1])]
                    s_w = tensors[tw]["scale"][ch if len(tensors[tw]["scale"]) > 1 else 0]
                    good = (q[:k, i].view(np.int8).tolist() == [int(v) for v in item]
                            and bias == int(tensors[tb]["data"][ch]) - zp(tin) * int(data.astype(np.int64).sum())
                            and close(mult, shift, sc(tin) * float(s_w) / sc(tout)))
                if not good:
                    err.append(where)
    return err


# ------------------------------------------------------------------ the cycle model, from the files alone
LIMIT = 60_000              # cycles for one layer; the longest takes 37,626


class FileSim(m.Sim):
    limit, name = LIMIT, "start"

    def __init__(self, stream, desc, expect, **kw):
        parts, self.desc, self.expect = split(stream), desc["layers"], expect
        flow = [s[3:] for s in convert.PLAN]
        layers = []
        for d, (src, dst) in zip(self.desc, flow):
            mine = parts[d["first_slice"]:d["first_slice"] + d["slices"]]
            layers.append(SimpleNamespace(l=SimpleNamespace(name=d["name"], cout=d["channels"]), src=src, dst=dst,
                                          settings=lambda *a: None, payloads=lambda cfg, mine=mine: mine))
        super().__init__(layers, maps={"img": desc["image_address"], **{b: d["address"] for d, (_, b) in zip(self.desc, flow)}}, **kw)
        self.done = 0

    def finish_tick(self):
        super().finish_tick()
        if self.t > self.limit:                 # a wrong file can make the controller wait for ever
            raise m.Err(f"{self.name}: still not finished after {LIMIT:,} cycles")

    def layer(self, q, s0, wait_img=False):
        self.limit, self.name = self.t + LIMIT, q.l.name
        r = super().layer(q, s0, wait_img)
        d = self.desc[self.done % len(self.desc)]
        a, n = d["expect_offset"], d["words"]
        want = np.frombuffer(self.expect[self.done // len(self.desc)], np.int8)[a:a + 8 * n].reshape(n, 8)
        per = d["height"] * d["words_per_row"]
        cut = np.s_[:d["channels"] * per, :d["valid_bytes"]]
        bad = self.act[d["address"]:d["address"] + n][cut] != want[cut]
        if bad.any():
            raise m.Err(f"{q.l.name}: {bad.sum()} of {bad.size} results are not what expect.bin says")
        self.done += 1
        return r


def run(stream, desc, tensors, ops, imgs, **kw):
    """error or None, cycles per image"""
    expect, want = [], []
    for x in imgs:
        expect.append(convert.expected(tensors, ops, desc, x)[0])
        v = convert.ref.run_graph(tensors, ops, x)
        want.append([v[g[1][5] if len(g[1]) > 4 else g[1][3]] for g in GEO.values()])
    try:
        ends = FileSim(stream, desc, expect, **kw).run_images(list(imgs), want)
    except (m.Err, AssertionError, IndexError, ValueError, TypeError) as e:
        return f"{type(e).__name__} {e}", 0
    return None, ends[-1] - ends[0]


def variant(seed):
    """the official model with other scales and zero points; seed 0: as it is"""
    tensors, ops, _, _ = load(FILE)
    if seed:
        rng = np.random.default_rng(seed)
        for t in (22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 36):
            tensors[t]["scale"] = (tensors[t]["scale"] * np.exp(rng.uniform(-1.3, 1.3))).astype("<f4")
            tensors[t]["zp"] = np.array([rng.integers(-128, -60) if t in RELU_OUT else rng.integers(-128, 128)])
        for t in (34, 35):
            tensors[t]["scale"], tensors[t]["zp"] = tensors[33]["scale"], tensors[33]["zp"]
    return tensors, ops


BROKEN = {                  # text in convert.py -> other text
    "zero point not in the bias": (" - zp_in * flat.sum(1)", ""),
    "window rows and columns swapped": ("flat = weight.reshape(", "flat = weight.transpose(0, 1, 3, 2).reshape("),
    "output channels in reverse order": ("full[:cout] = flat", "full[:cout] = flat[::-1]"),
    "header counts itself": ("[len(p) | final", "[len(p) + 1 | final"),
    "last slice not marked": ("| final << 11 ", ""),
    "shift one too small": ("    return -shift ", "    return max(-shift - 1, 0) "),
    "padding value 0": ("pad=zp_in", "pad=0"),
    "multipliers in front of the biases": ('np.array(l["bias"][ch], "<i4").view("<u8"), np.array(l["mult"][ch], "<i4").view("<u8")',
                                           'np.array(l["mult"][ch], "<i4").view("<u8"), np.array(l["bias"][ch], "<i4").view("<u8")'),
    "old_big the wrong way round": ("old_big=old_big", "old_big=not old_big"),
    "out_step from the input size": ("out_step=ho * -(-wo // N)", "out_step=h * wd"),
    "settings in front of every slice": ('if g == 0 else np.zeros(0, "<u8")', 'if True else np.zeros(0, "<u8")'),
    "last layer not marked": ('["c"]["last"] = 1', '["c"]["last"] = 0'),
    "limit of ReLU ignored": ("zp_out=zp_out, lo=lo", "zp_out=zp_out, lo=-128"),
    "zero point of the old map wrong": ("zp_old=zp_old", "zp_old=zp_sum"),
    "expected results in another order": ("out[:c, :, :w] = v", "out[:c, :, :w] = v[:, ::-1]"),
    "next image one layer too early": ('IMG_FREE = "s3_a"', 'IMG_FREE = "s2_b"'),
}


def broken(name):
    """loads convert.py with one text replaced"""
    text = (HERE / "convert.py").read_text(encoding="utf-8")
    a, b = BROKEN[name]
    assert text.count(a) == 1, f"{name}: text found {text.count(a)} times"
    space = {"__name__": "broken", "__file__": str(HERE / "convert.py")}
    exec(compile(text.replace(a, b), name, "exec"), space)
    return SimpleNamespace(**space)


def wide(t, ops):
    """128 instead of 64 channels between s3_a and s3_b"""
    for i in (14, 6):
        t[i]["data"], t[i]["scale"], t[i]["zp"] = (np.concatenate([t[i][f]] * 2) for f in ("data", "scale", "zp"))
        t[i]["shape"][0] = 128
    t[30]["shape"][3] = t[15]["shape"][3] = 128
    t[15]["data"] = np.concatenate([t[15]["data"]] * 2, axis=3)


def put(where, **kw):
    where.update(kw)


REFUSE = {                  # change of the model -> word in the message
    "scaling makes numbers larger": (lambda t, o: put(t[23], scale=t[23]["scale"] / 5000), "larger"),
    "scaling of the sum makes numbers larger": (lambda t, o: put(t[25], scale=t[25]["scale"] / 1e6), "larger"),
    "bias too large with the zero point": (lambda t, o: put(t[5], data=np.full(32, 2**31 - 1, "<i4")), "32 bits"),
    "sum can overflow": (lambda t, o: put(t[1], data=np.full(10, 2**31 - 100_000, "<i4")), "32 bits"),
    "zero point of the weights": (lambda t, o: put(t[9], zp=np.full(16, 3)), "zero point 0"),
    "ReLU6": (lambda t, o: put(o[1], act=3), "activation"),
    "dilation": (lambda t, o: put(o[2], dil_w=2), "dilation"),
    "padding 'valid'": (lambda t, o: put(o[2], padding=1), "padding"),
    "stride 3": (lambda t, o: put(o[4], stride_w=3, stride_h=3), "stride 3"),
    "strides differ": (lambda t, o: put(o[4], stride_w=1), "strides"),
    "pooling with another scale": (lambda t, o: put(t[34], scale=t[34]["scale"] * 2), "stay the same"),
    "pooling 4x4": (lambda t, o: put(o[12], kh=4, kw=4), "whole map"),
    "operators in another order": (lambda t, o: o.insert(0, o.pop()), "operators"),
    "layer reads another map": (lambda t, o: put(o[5], inputs=[28, 12, 18]), "another map"),
    "addition with swapped inputs": (lambda t, o: put(o[3], inputs=[24, 22]), "addition"),
    "input scale 1/255": (lambda t, o: put(t[0], scale=t[0]["scale"] / 255), "pixel - 128"),
    "no bias": (lambda t, o: put(o[14], inputs=[35, 7, -1]), "bias"),
    "K = 1152": (wide, "K = 1152"),
}
REFUSE_ADDR = {"output in the SRAM of the input": (dict(y2=1024), "same SRAM"),
               "result on top of the next image": (dict(v=2048), "next image"),
               "old map overwritten": (dict(x2=2048), "overwritten")}


def job(a):
    kind, arg = a
    if kind == "good":
        seed, kw = arg
        tensors, ops = variant(seed)
        stream, desc = convert.convert(tensors, ops)
        big = [d["settings"]["old_big"] for d in desc["layers"] if d["settings"]["add"]]
        err, cycles = run(stream, desc, tensors, ops, images()[4:6] if seed == 0 else images()[5:6] + images()[:1], **kw)
        return file_errors(stream, tensors), err, cycles, big
    if kind == "broken":
        out = []
        for seed in (0, 3):
            tensors, ops = variant(seed)
            tool = broken(arg)
            try:
                stream, desc = tool.convert(tensors, ops)
            except tool.Unsupported as e:
                return f"refused ({e})", ""
            bad = file_errors(stream, tensors)
            keep, convert.expected = convert.expected, tool.expected
            sim = run(stream, desc, tensors, ops, images()[5:6])[0] if split(stream) else "headers wrong"
            convert.expected = keep
            out.append((f"{len(bad)} errors, first: {bad[0]}" if bad else "", sim or ""))
        return tuple(next((x for x in col if x), "") for col in zip(*out))
    if kind == "bits":
        tensors, _ = variant(0)
        stream, desc = convert.convert(*variant(0))
        # half of the places anywhere, that is mostly in weights; half in headers, settings, parameters
        other, pos = [], 0
        for i, p in enumerate(split(stream)):
            n_cfg = 4 * (i in {d["first_slice"] for d in desc["layers"]})
            other += [pos, *range(pos + 1, pos + 1 + n_cfg), *range(pos + 1 + len(p) - 9, pos + 1 + len(p))]
            pos += 1 + len(p)
        rng, missed = np.random.default_rng(arg), 0
        for bit in [*rng.choice(8 * len(stream), 60, replace=False),
                    *(rng.choice(other, 60) * 64 + rng.integers(0, 64, 60))]:
            d = bytearray(stream)
            d[bit // 8] ^= 1 << bit % 8
            missed += not file_errors(bytes(d), tensors)
        return missed
    name, (change, word) = arg, {**REFUSE, **REFUSE_ADDR}[arg]
    tensors, ops = copy.deepcopy(variant(0))
    keep = dict(convert.ADDR)
    change(tensors, ops) if callable(change) else convert.ADDR.update(change)
    try:
        convert.convert(tensors, ops)
        return None
    except convert.Unsupported as e:
        return str(e) if word in str(e) else None
    finally:
        convert.ADDR.update(keep)


def small_pool():
    """average of 8, 32 and 64 pixels; only the pooling layer is read"""
    out = []
    for h in (1, 4, 8):
        tensors, ops = copy.deepcopy(variant(0))
        tensors[33]["shape"], ops[12]["kh"] = [1, h, 8, 64], h
        try:
            convert.read_layer(tensors, ops, convert.PLAN[9], {"x3": 33})
            out.append("")
        except convert.Unsupported as e:
            out.append(str(e))
    assert "average of 8 pixels" in out[0] and "average of 32 pixels" in out[1] and not out[2], out


def command_line():
    """the program itself: files, both image formats, nothing written when it refuses"""
    raw = (np.stack(images()[4:7]) + 128).astype(np.uint8).reshape(3, -1)
    tensors, ops, _, _ = load(FILE)
    with tempfile.TemporaryDirectory(dir=HERE.parent) as tmp:
        tmp = Path(tmp)
        go = lambda *a: subprocess.run([sys.executable, "-B", str(HERE / "convert.py"), *map(str, a)], capture_output=True, text=True)  # noqa: E731
        raw.tofile(tmp / "plain.raw")
        np.hstack((np.array([[2], [9], [2]], np.uint8), raw)).tofile(tmp / "labelled.raw")
        (tmp / "junk.tflite").write_bytes(b"not a model" * 9)
        (tmp / "cut.raw").write_bytes(raw.tobytes()[:-5])
        a, b = go(FILE, tmp / "a", "--images", tmp / "plain.raw"), go(FILE, tmp / "b", "--images", tmp / "labelled.raw")
        assert a.returncode == b.returncode == 0, a.stderr + b.stderr
        read = lambda d, f: (tmp / d / f).read_bytes()          # noqa: E731
        assert all(read("a", f) == read("b", f) for f in ("weights.bin", "images.bin", "expect.bin"))
        assert read("a", "weights.bin") == convert.convert(tensors, ops)[0]
        assert read("a", "images.bin") == bytes(x ^ 0x80 for x in raw.tobytes())
        ja, jb = json.loads(read("a", "layers.json")), json.loads(read("b", "layers.json"))
        assert len(read("a", "expect.bin")) == 3 * ja["expect_bytes"] and "label" not in ja["images"][0]
        assert [i["label"] for i in jb["images"]] == [2, 9, 2]
        for i, x in enumerate(images()[4:7]):
            out = ja["images"][i]["result"]
            assert out == convert.ref.run_graph(tensors, ops, x)[36].reshape(-1).tolist()
            assert out[ja["images"][i]["best"]] == max(out)
        for bad in ((tmp / "junk.tflite", tmp / "c"), (FILE, tmp / "c", "--images", tmp / "cut.raw")):
            r = go(*bad)
            assert r.returncode == 1 and "REFUSED" in r.stdout and not (tmp / "c").exists(), r.stdout + r.stderr


def main():
    t0, ok = time.time(), True
    ours = [(f[0], *f[1:]) for f in convert.FIELDS]
    ok &= sorted(ours) == sorted(SPEC_FIELDS) == sorted(tuple(f) for f in m.FIELDS)
    print(f"bit table of the spec, {len(SPEC_FIELDS)} fields: {'same in convert.py and npu_model.py' if ok else 'DIFFERENT'}")
    jobs = [("good", (0, {})), ("good", (0, dict(wb=10, resident=True)))] + [("good", (s, {})) for s in range(1, 7)]
    jobs += [("broken", b) for b in BROKEN] + [("bits", s) for s in range(8)] + [("refuse", r) for r in {**REFUSE, **REFUSE_ADDR}]
    with Pool(8) as p:
        res = p.map(job, jobs, chunksize=1)
    seen, missed = set(), 0
    for (kind, arg), r in zip(jobs, res):
        if kind == "good":
            bad, err, cycles, big = r
            ok &= not bad and err is None
            seen |= set(big)
            name = ("official model" if arg[0] == 0 else f"other scales {arg[0]}") + (", all on chip" if arg[1] else "")
            print(f"{name}: file {'WRONG ' + str(bad[:3]) if bad else 'right'}, "
                  f"{'WRONG ' + err if err else f'all layers right, {cycles:,} cycles'}, old_big {big}")
        elif kind == "broken":
            ok &= any(r)
            print(f"broken on purpose ({arg}): " + (f"file check: {r[0] or '-'}; cycle model: {r[1] or '-'}" if any(r) else "MISSED"))
        elif kind == "bits":
            missed += r
        else:
            ok &= r is not None
            print(f"refused ({arg}): {r or 'NOT REFUSED'}")
    ok &= missed == 0 and seen == {0, 1}
    print(f"one wrong bit in the file, 960 random places: {missed} not found; old_big seen: {sorted(seen)}")
    small_pool()
    print("average of 8 and 32 pixels refused, of 64 accepted")
    command_line()
    print("command line: files, image formats and refusals right")
    print(("PASS" if ok else "FAIL") + f"  {time.time() - t0:.0f} s")
    return not ok


if __name__ == "__main__":
    sys.exit(main())
