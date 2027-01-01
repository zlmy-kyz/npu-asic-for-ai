"""make_data.py OUT [N] : what the programs with the NPU need, from the official model.
  weights.bin   photos.bin (as they come: 3072 bytes, 0 .. 255)   results.bin (10 scores each)
  expect0.bin   all layers of photo 0                             layers.h   where the layers are
N photos (32), made up by npu_v0/board/jtag/make_images.py. Needs numpy."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

NPU = Path(__file__).resolve().parents[3] / "npu_v0"
out, n = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "32"
out.mkdir(parents=True, exist_ok=True)
subprocess.run([sys.executable, "-B", NPU / "board/jtag/make_images.py", out / "photos.bin", n], check=True)
subprocess.run([sys.executable, "-B", NPU / "tools/convert.py", NPU / "model/pretrainedResnet_quant.tflite", out, "--images", out / "photos.bin"],
               check=True, stdout=subprocess.DEVNULL)
d = json.loads((out / "layers.json").read_text())
np.array([i["result"] for i in d["images"]], np.int8).tofile(out / "results.bin")
(out / "expect0.bin").write_bytes((out / "expect.bin").read_bytes()[:d["expect_bytes"]])
rows = ["  {%d, %d, %d, %d, %d}," % (q["address"], q["words"], q["channels"] * q["height"] * q["words_per_row"], q["valid_bytes"], q["expect_offset"]) for q in d["layers"]]
(out / "layers.h").write_text("// from make_data.py: place in the buffer, words, words that count, bytes per word, place in expect0.bin\n"
                              "typedef struct { uint16_t address, words, used, valid; uint32_t offset; } layer_t;\n"
                              "#define LAYERS %d\n#define LAYERS_MAX_WORDS %d\nstatic const layer_t layers[LAYERS] = {\n%s\n};\n"
                              % (len(rows), max(q["words"] for q in d["layers"]), "\n".join(rows)))
