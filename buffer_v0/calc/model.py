"""Cost model of the 8x8 output-stationary array (array_v0/RTL 7a300d0).

Shared by estimate.py (tables) and check_tiling.py (functional check).
Everything here is an estimate from the array timing table, not a simulation
of the RTL.

Mapping used for a convolution (C = A * B, A is 8 x K, B is K x 8):
  A row i    = weights of output channel i       -> in_a, one word per cycle
  B column j = window of output pixel j          -> in_b, 8 pixels next to
                                                    each other in one image row
  K          = kh * kw * Cin, order c, dy, dx (dx fastest)
Row i of the result is one output channel, 8 neighbouring pixels, which is
the same word format as the input feature map: no transpose needed.
"""
from dataclasses import dataclass
from math import ceil

N = 8
GAP = 3 * N - 2          # min distance of two in_last (22)
TAIL = 3 * N + 1         # first item to last output row is K + 25 cycles
PARAM_B = 9              # per output channel: bias 4 + multiplier 4 + shift 1


@dataclass
class Layer:
    name: str
    kind: str            # conv, dw (depthwise), fc
    h: int               # input height, width, channels
    w: int
    cin: int
    kh: int
    kw: int
    stride: int
    cout: int
    note: str = ""

    @property
    def ho(self): return ceil(self.h / self.stride)

    @property
    def wo(self): return ceil(self.w / self.stride)

    @property
    def k(self): return self.kh * self.kw * (1 if self.kind == "dw" else self.cin)

    @property
    def macs(self): return self.ho * self.wo * self.cout * self.k

    @property
    def weights(self): return self.k * self.cout

    @property
    def in_b(self): return self.h * self.w * self.cin

    @property
    def out_b(self): return self.ho * self.wo * self.cout

    # --- tiling ---
    @property
    def pix_groups(self): return self.ho * ceil(self.wo / N)

    @property
    def ch_groups(self):
        # depthwise: every output channel needs its own activations, but the
        # array shares B between all rows, so only one row of a block is used
        return self.cout if self.kind == "dw" else ceil(self.cout / N)

    @property
    def blocks(self): return self.pix_groups * self.ch_groups

    # --- activation words (8 neighbouring pixels of one channel) per block ---
    @property
    def reads(self):
        """Worst case number of 64-bit activation words one block reads."""
        pl = pad_left(self.w, self.kw, self.stride)
        worst = 0
        for x0 in range(0, self.wo, N):
            xs = {((x0 + j) * self.stride + dx - pl) // N
                  for j in range(N) if x0 + j < self.wo for dx in range(self.kw)
                  if 0 <= (x0 + j) * self.stride + dx - pl < self.w}
            worst = max(worst, len(xs))
        return worst * self.kh * (1 if self.kind == "dw" else self.cin)

    # --- cycles ---
    def interval(self, shadow=True, act_words=1):
        """Cycles from one block to the next."""
        base = max(self.k, GAP) if shadow else self.k + GAP
        return max(base, ceil(self.reads / act_words))

    def cycles(self, shadow=True, act_words=1):
        return (self.blocks - 1) * self.interval(shadow, act_words) + self.k + TAIL


def pad_left(size, k, s):
    """Keras 'same' padding: total padding, smaller half first."""
    total = max((ceil(size / s) - 1) * s + k - size, 0)
    return total // 2


def resnet8(f=16):
    """MLPerf Tiny image classification model, f = filters of the first stage."""
    a, b, c = f, 2 * f, 4 * f
    return [
        Layer("conv1", "conv", 32, 32, 3, 3, 3, 1, a),
        Layer("s1_a", "conv", 32, 32, a, 3, 3, 1, a),
        Layer("s1_b", "conv", 32, 32, a, 3, 3, 1, a, "+shortcut"),
        Layer("s2_a", "conv", 32, 32, a, 3, 3, 2, b),
        Layer("s2_1x1", "conv", 32, 32, a, 1, 1, 2, b, "shortcut"),
        Layer("s2_b", "conv", 16, 16, b, 3, 3, 1, b, "+shortcut"),
        Layer("s3_a", "conv", 16, 16, b, 3, 3, 2, c),
        Layer("s3_1x1", "conv", 16, 16, b, 1, 1, 2, c, "shortcut"),
        Layer("s3_b", "conv", 8, 8, c, 3, 3, 1, c, "+shortcut"),
        Layer("fc", "fc", 1, 1, c, 1, 1, 1, 10),
    ]


def resnet8_live(f=16):
    """Activation bytes alive during each layer.

    The shortcut addition is done while the second convolution of a stage is
    written out, and the sum overwrites the shortcut, so it needs no space.
    """
    x1 = 32 * 32 * f                      # output of conv1 / stage 1
    x2, x3 = x1 // 2, x1 // 4             # outputs of stage 2 and 3
    return {
        "conv1": (32 * 32 * 3, x1),
        "s1_a": (x1, x1), "s1_b": (x1, x1),
        "s2_a": (x1, x2), "s2_1x1": (x1, x2, x2), "s2_b": (x2, x2),
        "s3_a": (x2, x3), "s3_1x1": (x2, x3, x3), "s3_b": (x3, x3),
        "fc": (4 * f, 10),
    }


def mobilenet_v1_025():
    """MLPerf Tiny visual wake words: 96x96x3, width 0.25, 2 classes."""
    out = [Layer("conv1", "conv", 96, 96, 3, 3, 3, 2, 8)]
    h, c = 48, 8
    for i, (s, co) in enumerate([(1, 16), (2, 32), (1, 32), (2, 64), (1, 64), (2, 128),
                                 (1, 128), (1, 128), (1, 128), (1, 128), (1, 128),
                                 (2, 256), (1, 256)]):
        out.append(Layer(f"dw{i}", "dw", h, h, c, 3, 3, s, c))
        h = ceil(h / s)
        out.append(Layer(f"pw{i}", "conv", h, h, c, 1, 1, 1, co))
        c = co
    return out + [Layer("fc", "fc", 1, 1, 256, 1, 1, 1, 2)]


def ds_cnn():
    """MLPerf Tiny keyword spotting: 49x10x1, 64 channels, 12 classes."""
    out = [Layer("conv1", "conv", 49, 10, 1, 10, 4, 2, 64)]
    for i in range(4):
        out.append(Layer(f"dw{i}", "dw", 25, 5, 64, 3, 3, 1, 64))
        out.append(Layer(f"pw{i}", "conv", 25, 5, 64, 1, 1, 1, 64))
    return out + [Layer("fc", "fc", 1, 1, 64, 1, 1, 1, 12)]


def autoencoder():
    """MLPerf Tiny anomaly detection: fully connected layers only."""
    d = [640, 128, 128, 128, 128, 8, 128, 128, 128, 128, 640]
    return [Layer(f"fc{i}", "fc", 1, 1, a, 1, 1, 1, b) for i, (a, b) in enumerate(zip(d, d[1:]))]


def weight_slices(layers):
    """(bytes, compute cycles) of every group of 8 output channels, in order.

    A slice is used for all pixels of the layer before the next one is needed.
    """
    out = []
    for l in layers:
        per = 1 if l.kind == "dw" else N
        for _ in range(l.ch_groups):
            out.append((l.k * per + per * PARAM_B, l.pix_groups * l.interval()))
        b, c = out[-1]
        out[-1] = (b, c + TAIL)
    return out


def run_with_dma(layers, image_bytes, rate, images=4):
    """Steady-state cycles per image when weights are streamed in.

    Two weight banks: slice s is loaded into bank s % 2 once slice s-2 is
    finished; it is computed once it is loaded and slice s-1 is finished.
    The DMA moves `rate` bytes per cycle and does one thing at a time.
    """
    slices = weight_slices(layers)
    dma = 0.0
    done = [0.0, 0.0]                     # finish time of the last two slices
    ends = []
    for _ in range(images):
        dma += image_bytes / rate         # next image goes into a free bank
        img_ready = dma
        for i, (nbytes, cyc) in enumerate(slices):
            dma = max(dma, done[-2]) + nbytes / rate
            start = max(dma, done[-1], img_ready if i == 0 else 0)
            done = [done[-1], start + cyc]
        ends.append(done[-1])
    return ends[-1] - ends[-2]
