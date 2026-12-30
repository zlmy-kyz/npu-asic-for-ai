"""Self-test of the NPU on the PYNQ-Z2: all images of images.bin, compared with the
results of the TFLite reference in layers.json. If one is wrong, it is run again layer
by layer and the first wrong layer is named.

    sudo -E python3 selftest.py [FOLDER] [--images N]
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np
from pynq import Clocks

from npu import Npu, NpuError

CLASSES = "airplane automobile bird cat deer dog frog horse ship truck".split()


def main(argv=None, **kw):
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?", default=str(Path(__file__).resolve().parent))
    ap.add_argument("--images", type=int, default=0, help="only the first N")
    a = ap.parse_args(argv)
    folder = Path(a.folder)
    npu = Npu(folder, **kw)
    print("clock of the NPU: %.1f MHz%s" % (Clocks.fclk0_mhz, "" if abs(Clocks.fclk0_mhz - 100) < 1 else ", but it is made for 100"))
    # images.bin is what the hardware reads: pixel - 128
    images = np.fromfile(str(folder / "images.bin"), np.uint8).reshape(-1, 3, 32, 32) ^ 0x80
    want = np.array([i["result"] for i in npu.info["images"]], np.int8)
    if len(images) != len(want):
        print("images.bin and layers.json do not belong together")
        return 1
    n = min(a.images, len(images)) if a.images else len(images)
    images, want = images[:n], want[:n]

    t = time.time()
    try:
        got, cycles = npu.run(images)
    except NpuError as e:
        print("STOPPED:", e)
        return 1
    t = time.time() - t
    wrong = [i for i in range(n) if (got[i] != want[i]).any()]
    print("%d images, %d with a wrong result" % (n, len(wrong)))
    print("cycles per image: %s" % (cycles[1] if n > 2 else cycles[-1]))
    print("with the ARM side: %.2f ms per image" % (1000 * t / n))
    labels = [i.get("label") for i in npu.info["images"][:n]]
    if labels[0] is not None:
        print("right class: %d of %d" % (sum(int(g.argmax()) == k for g, k in zip(got, labels)), n))
    for i in range(min(n, 5)):
        print("  image %d: %s %s" % (i, CLASSES[int(got[i].argmax())], got[i].tolist()))
    if wrong:
        i = wrong[0]
        print("image %d gives %s\n  expected %s" % (i, got[i].tolist(), want[i].tolist()))
        size = npu.info["expect_bytes"]
        with open(str(folder / "expect.bin"), "rb") as f:
            f.seek(i * size)
            bad = npu.wrong_layer(images[i], f.read(size))
        if bad:
            print("first wrong layer: %d (%s), %d bytes" % (bad[0]["n"], bad[0]["name"], bad[1]))
        else:
            print("layer by layer everything is right: timing, or the way results are read")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
