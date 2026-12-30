"""Reads the few parts of a .tflite file that are needed here: tensors with
their quantization, operators with their options. Plain numpy, no TensorFlow.

A .tflite file is a flatbuffer. Field numbers are the positions in the tables of
tensorflow/compiler/mlir/lite/schema/schema.fbs (a union counts as two).
"""
import struct
from pathlib import Path

import numpy as np

OPS = {0: "ADD", 1: "AVERAGE_POOL_2D", 3: "CONV_2D", 9: "FULLY_CONNECTED", 22: "RESHAPE", 25: "SOFTMAX"}
TYPES = {0: np.dtype("<f4"), 2: np.dtype("<i4"), 3: np.dtype("u1"), 4: np.dtype("<i8"), 9: np.dtype("i1")}
OPTIONS = {     # name: (field number, struct format, default)
    "CONV_2D": dict(padding=(0, "b", 0), stride_w=(1, "<i", 0), stride_h=(2, "<i", 0), act=(3, "b", 0),
                    dil_w=(4, "<i", 1), dil_h=(5, "<i", 1)),
    "AVERAGE_POOL_2D": dict(padding=(0, "b", 0), stride_w=(1, "<i", 0), stride_h=(2, "<i", 0),
                            kw=(3, "<i", 0), kh=(4, "<i", 0), act=(5, "b", 0)),
    "ADD": dict(act=(0, "b", 0), pot_scale_int16=(1, "?", True)),
    "FULLY_CONNECTED": dict(act=(0, "b", 0), weights_format=(1, "b", 0), keep_num_dims=(2, "?", False)),
}


class Table:
    def __init__(self, d, pos):
        self.d, self.pos = d, pos
        self.vt = pos - struct.unpack_from("<i", d, pos)[0]
        self.vlen = struct.unpack_from("<H", d, self.vt)[0]

    def at(self, i):
        off = 4 + 2 * i
        o = struct.unpack_from("<H", self.d, self.vt + off)[0] if off < self.vlen else 0
        return self.pos + o if o else None

    def num(self, i, fmt, default):
        p = self.at(i)
        return default if p is None else struct.unpack_from(fmt, self.d, p)[0]

    def ref(self, i):
        p = self.at(i)
        return None if p is None else p + struct.unpack_from("<I", self.d, p)[0]

    def table(self, i):
        p = self.ref(i)
        return None if p is None else Table(self.d, p)

    def vec(self, i, dtype):
        p = self.ref(i)
        if p is None:
            return np.zeros(0, dtype)
        n = struct.unpack_from("<I", self.d, p)[0]
        return np.frombuffer(self.d, dtype, n, p + 4)

    def tables(self, i):
        p = self.ref(i)
        n = struct.unpack_from("<I", self.d, p)[0]
        return [Table(self.d, q + struct.unpack_from("<I", self.d, q)[0]) for q in range(p + 4, p + 4 + 4 * n, 4)]


def load(path):
    """returns (tensors, operators, inputs, outputs) of the only subgraph"""
    d = Path(path).read_bytes()
    if d[4:8] != b"TFL3":
        raise ValueError("not a .tflite file")
    model = Table(d, struct.unpack_from("<I", d, 0)[0])
    codes = [max(c.num(0, "b", 0), c.num(3, "<i", 0)) for c in model.tables(1)]
    buffers = [b.vec(0, np.uint8) for b in model.tables(4)]
    graph, = model.tables(2)
    tensors = []
    for t in graph.tables(0):
        q = t.table(4)
        shape, raw = t.vec(0, "<i4").tolist(), buffers[t.num(2, "<I", 0)]
        kind = TYPES.get(t.num(1, "b", 0))
        if kind is None:
            raise ValueError(f"tensor of unknown type {t.num(1, 'b', 0)}")
        tensors.append(dict(
            name=t.vec(3, np.uint8).tobytes().decode(), shape=shape, dtype=kind,
            data=raw.tobytes() and np.frombuffer(raw.tobytes(), kind).reshape(shape),
            scale=q.vec(2, "<f4") if q else np.zeros(0, "<f4"), zp=q.vec(3, "<i8") if q else np.zeros(0, "<i8"),
            axis=q.num(6, "<i", 0) if q else 0))
    ops = []
    for o in graph.tables(3):
        code, opt = codes[o.num(0, "<I", 0)], o.table(4)
        name = OPS.get(code, f"operator {code}")
        ops.append(dict(op=name, inputs=o.vec(1, "<i4").tolist(), outputs=o.vec(2, "<i4").tolist(),
                        **{k: opt.num(*v) if opt else v[2] for k, v in OPTIONS.get(name, {}).items()}))
    return tensors, ops, graph.vec(1, "<i4").tolist(), graph.vec(2, "<i4").tolist()


if __name__ == "__main__":
    import sys
    tensors, ops, i, o = load(sys.argv[1])
    print("inputs", i, "outputs", o)
    for n, t in enumerate(tensors):
        s, z = t["scale"], t["zp"]
        print(f"t{n:<3} {t['dtype'].name:7} {str(t['shape']):18} {'const' if len(t['data']) else '     '} "
              f"scale {len(s)}x {s.min():.6g}..{s.max():.6g} zp {sorted(set(z.tolist()))}  {t['name'][-60:]}" if len(s) else
              f"t{n:<3} {t['dtype'].name:7} {t['shape']} {t['data']}  {t['name'][-60:]}")
    for op in ops:
        print(op)
