"""Made-up test images: noise, smooth blobs, edges, black and white pixels, waves.
    python make_images.py FILE N        FILE for pack.py --images
They prove that the hardware calculates right, not that it knows a cat.
"""
import sys

import numpy as np

r, out = np.random.default_rng(20261231), []
yy, xx = np.mgrid[0:32, 0:32]
for i in range(int(sys.argv[2])):
    kind = i % 5
    if kind == 0:
        im = r.integers(0, 256, (3, 32, 32))
    elif kind == 1:                         # closest to a photo
        s = int(r.integers(3, 9))
        c, q = r.integers(0, 256, (3, s, s)).astype(float), np.linspace(0, s - 1, 32)
        rows = np.array([[np.interp(q, np.arange(s), c[ch, a]) for a in range(s)] for ch in range(3)])
        im = np.array([[np.interp(q, np.arange(s), rows[ch, :, b]) for b in range(32)] for ch in range(3)]).transpose(0, 2, 1)
    elif kind == 2:
        a, b = r.integers(0, 256, (2, 3))
        edge = np.cos(r.uniform(0, 6.3)) * (xx - 16) + np.sin(r.uniform(0, 6.3)) * (yy - 16) > r.uniform(-8, 8)
        im = np.where(edge, a[:, None, None], b[:, None, None])
    elif kind == 3:
        im = r.integers(0, 2, (3, 32, 32)) * 255
    else:
        u, v = r.uniform(.1, 1.5, (2, 3))
        im = 127 + 127 * np.sin(u[:, None, None] * xx + v[:, None, None] * yy)
    out.append(np.clip(im, 0, 255).astype(np.uint8))
np.stack(out).tofile(sys.argv[1])
