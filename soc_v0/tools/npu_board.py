"""npu_board.py DIR PORT ... : the SoC with the NPU on the PYNQ-Z2. DIR: folder made by
setup.sh DIR npu, with the programs built (tools/build_sw.py) and the bitstream loaded
(soc_v0/fpga/program.tcl). PORT: COM8 for example.

    npu_board.py DIR PORT test [NAME ...]      all test programs of the NPU, or those named, in that order
    npu_board.py DIR PORT demo [PICTURE ...]   sends pictures, the board says what it sees;
                                               without pictures: made-up ones
The demo compares every answer with the one of the TFLite reference on the PC.
"""
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

SOC = Path(__file__).resolve().parents[1]
NPU = SOC.parent / "npu_v0"
CLASSES = "airplane automobile bird cat deer dog frog horse ship truck".split()
dir_ = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(dir_ / "tools"))
import rvtool                                                   # noqa: E402

board = rvtool.Board(sys.argv[2], int(os.environ.get("BAUD", 921600)))


def tests():
    sent = bytes((i * 7 + 3) & 255 for i in range(3000))        # for npu_irq
    old = r"timer \d+, software 5, uart 5 interrupts, 0 wrong results"
    # name, program, what it must say, what is sent to it. The programs follow each other without a
    # reset; leave_*: end with the interrupt of the NPU on, and the old program after them must not notice
    table = [("npu_layers", "npu_layers", r"^PASS", b""), ("npu_test", "npu_test", r"^PASS", b""), ("npu_err", "npu_err", r"^PASS", b""),
             ("npu_api", "npu_api", r"^PASS", b""), ("npu_mix", "npu_mix", r"^PASS", b""), ("npu_irq", "npu_irq", r"^PASS", sent),
             ("hello", "hello", r"332833500", b""),
             ("leave_trap", "npu_leave", r"NPU pending, the program ends in a trap\n\n\[trap\] mcause=0x00000002", b"T"), ("irq_test", "irq_test", old, b""),
             ("leave_return", "npu_leave", r"NPU pending, the program returns", b"R"), ("irq_test", "irq_test", old, b""),
             ("hello_npu", "hello_npu", r"332833500.*\n\n\[npu behind it: \d+ images, 0 wrong", b""),
             ("ctest_npu", "ctest_npu", r"\[npu behind it: \d+ images, 0 wrong", b""),
             ("coremark_npu", "coremark_npu", r"Correct operation validated(?s:.*)\[npu behind it: \d+ images, 0 wrong", b"")]
    only, bad = sys.argv[4:], 0
    if only:
        table = [next(x for x in table if x[0] == n) for n in only]
    for name, program, must, send in table:
        print("== " + name, flush=True)
        out = board.run(str(dir_ / "build/sw" / (program + ".bin")), timeout=float(os.environ.get("SILENT", 40)), echo=False, send=send)
        ok = re.search(must, out, re.M) is not None
        if name == "ctest_npu":
            ok &= out.startswith((dir_ / "sw/ctest/expected.txt").read_text(encoding="utf-8").rstrip("\n"))
        keep = r"photos,|interrupt|CPU at|Sobel runs|^images|behind it|CoreMark/MHz|Total time|WRONG|FAIL|\[trap|bytes wrong"
        print("\n".join("   " + x for x in out.splitlines() if re.search(keep, x)))
        print("%s %s" % ("ok  " if ok else "BAD ", name), flush=True)
        bad += not ok
    print("FAILED" if bad else "PASS")
    return bad


def pictures(names):
    from PIL import Image
    if not names:
        raw = Path(tempfile.mkdtemp()) / "x"
        subprocess.run([sys.executable, "-B", str(NPU / "board/jtag/make_images.py"), str(raw), "10"], check=True)
        return ["made up %d" % i for i in range(10)], np.fromfile(raw, np.uint8).reshape(-1, 3, 32, 32)
    out = []
    for n in names:                                             # the middle square, 32 x 32
        im = Image.open(n).convert("RGB")
        w = min(im.size)
        x, y = (im.width - w) // 2, (im.height - w) // 2
        out.append(np.asarray(im.crop((x, y, x + w, y + w)).resize((32, 32), Image.LANCZOS)).transpose(2, 0, 1))
    return names, np.stack(out)


def reference(images):
    with tempfile.TemporaryDirectory(dir=dir_ / "build") as t:
        images.tofile(Path(t) / "raw")
        subprocess.run([sys.executable, "-B", str(NPU / "tools/convert.py"), str(NPU / "model/pretrainedResnet_quant.tflite"), t,
                        "--images", str(Path(t) / "raw")], check=True, stdout=subprocess.DEVNULL)
        import json
        return [i["result"] for i in json.loads((Path(t) / "layers.json").read_text())["images"]]


def demo():
    names, images = pictures(sys.argv[4:])
    right, bad = reference(images), 0
    board.load((dir_ / "build/sw/npu_demo.bin").read_bytes())
    board.go()
    board.wait(b"NPU READY\r\n", 5, False)
    for name, im, want in zip(names, images, right):
        t = time.time()
        board.s.write(b"I" + im.tobytes())
        assert board.read(1, 3) == b"K", "no answer"
        *scores, best, cycles = struct.unpack("<10bBxi", board.read(16, 3))
        t = time.time() - t
        ok = scores == want and best == int(np.argmax(want)) and cycles > 0
        bad += not ok
        print("%-24s %-10s  score %4d, next %4d   %d cycles = %.2f ms in the NPU, %.0f ms with the serial port   %s"
              % (Path(name).name, CLASSES[best], scores[best], sorted(scores)[-2], cycles, cycles / 1e5, 1000 * t, "same as on the PC" if ok else "WRONG, PC: %s" % want))
    board.s.write(b"Q")
    print("FAILED" if bad else "PASS")
    return bad


sys.exit(1 if {"test": tests, "demo": demo}[sys.argv[3]]() else 0)
