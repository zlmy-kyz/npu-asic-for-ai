"""Golden model of the array (spec v0.1), in two independent layers.

Result layer: C = A @ B with numpy, wrapped to INT32 two's complement.
Timing layer: the closed formulas of the spec's timing section. With in_last
on the port in cycle L, row N-1-r of C is on the output in cycle L+2N+2+r.
Nothing here looks at the RTL's internal structure.
"""
import numpy as np


def matmul32(a, b):
    """a: N x K int8, b: K x N int8 -> N x N int32 (wraps around)."""
    c = a.astype(np.int64) @ b.astype(np.int64)
    return (c & 0xFFFFFFFF).astype(np.uint32).view(np.int32)


def min_gap(n):
    """Minimum distance between two in_last, in cycles."""
    return 3 * n - 2


def out_schedule(n, last_cycle):
    """[(cycle, row)] in which the block that ended in last_cycle is output."""
    return [(last_cycle + 2 * n + 2 + r, n - 1 - r) for r in range(n)]


class Block:
    """One output block, with inputs and expected rows packed for the ports
    (element i in bits [i*width +: width])."""

    def __init__(self, a, b):
        self.a = np.asarray(a, dtype=np.int8)
        self.b = np.asarray(b, dtype=np.int8)
        n, self.k = self.a.shape
        assert self.b.shape == (self.k, n)
        self.c = matmul32(self.a, self.b)
        ab, bb = self.a.T.tobytes(), self.b.tobytes()
        self.in_a = [int.from_bytes(ab[i * n:(i + 1) * n], "little") for i in range(self.k)]
        self.in_b = [int.from_bytes(bb[i * n:(i + 1) * n], "little") for i in range(self.k)]
        self.rows = [int.from_bytes(self.c[r].astype("<i4").tobytes(), "little") for r in range(n)]


def unpack32(value, n):
    return np.frombuffer(value.to_bytes(4 * n, "little"), dtype="<i4").tolist()
