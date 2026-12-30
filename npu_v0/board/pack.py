"""Collects what has to be copied to the PYNQ-Z2 in one folder.

    python pack.py OUTDIR [--fpga DIR with npu.bit and npu.hwh] [--images FILE]

FILE: images for tools/convert.py. Without it 16 made-up ones are taken (noise, plain,
stripes): they prove that the hardware calculates right, not that it knows a cat.
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
NPU = HERE.parent
sys.path.insert(0, str(NPU / "calc"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir"), ap.add_argument("--fpga"), ap.add_argument("--images")
    a = ap.parse_args()
    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    raw = a.images
    if not raw:
        from check_official import images
        raw = out / "made_up.raw"
        (np.stack(images(16)) + 128).astype(np.uint8).tofile(raw)
    r = subprocess.run([sys.executable, "-B", str(NPU / "tools" / "convert.py"), str(NPU / "model" / "pretrainedResnet_quant.tflite"),
                        str(out), "--images", str(raw)])
    if r.returncode:
        return r.returncode
    for f in ("npu.py", "selftest.py"):
        shutil.copy(HERE / f, out)
    if a.fpga:
        for f in ("npu.bit", "npu.hwh"):
            shutil.copy(Path(a.fpga) / f, out)
    if not a.images:
        Path(raw).unlink()
    print("in", out, ":", ", ".join(sorted(p.name for p in out.iterdir())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
