"""Files for tb_npu.sv, made with the conversion tool from the official model:
  mem.hex     the external memory: weight stream and images, 64-bit words with addresses
  expect.hex  the right result of every layer of every image (expect.bin of the tool)
  layers.txt  per layer: address, words, channels, height, words per row, valid bytes, offset in words
Usage: python npu_files.py OUTDIR
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "tools"), str(HERE.parent / "calc")]
import convert                                                 # noqa: E402
from check_official import FILE, images                        # noqa: E402
from tflite_file import load                                   # noqa: E402

WGT, IMG, N_IMG = 0x400, 0x3000, 4          # word addresses, the same as in tb_npu.sv


def hexfile(path, parts):
    with open(path, "w", newline="\n") as f:
        for at, data in parts:
            f.write(f"@{at:x}\n" + "\n".join(f"{w:016x}" for w in np.frombuffer(data, "<u8").tolist()) + "\n")


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    tensors, ops, inputs, _ = load(FILE)
    stream, desc = convert.convert(tensors, ops, inputs)
    imgs = [images()[i] for i in (4, 0, 5, 6)][:N_IMG]
    hexfile(out / "mem.hex", [(WGT, stream)] + [(IMG + 0x200 * i, x.astype(np.int8).tobytes()) for i, x in enumerate(imgs)])
    hexfile(out / "expect.hex", [(0, b"".join(convert.expected(tensors, ops, desc, x)[0] for x in imgs))])
    (out / "layers.txt").write_text("".join(
        f"{d['address']} {d['words']} {d['channels']} {d['height']} {d['words_per_row']} {d['valid_bytes']} {d['expect_offset'] // 8}\n"
        for d in desc["layers"]), newline="\n")
    print(f"{N_IMG} images, {len(desc['layers'])} layers, {desc['words']} words, {desc['expect_bytes']} bytes of results per image")


if __name__ == "__main__":
    main()
