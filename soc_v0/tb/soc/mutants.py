#!/usr/bin/env python3
"""mutants.py DIR [WORD] : does step 4 notice errors? DIR: folder made by run.sh. Each error is
put into a copy, one at a time, and the test named with it must fail. Exit code 0: all found."""
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

T, D, P = "rtl/soc/soc.sv", "sw/npu/npu.c", "sw/npu_test/main.c"
LAYERS, MIX, ERR = ["npu_layers"], ["npu_mix"], ["npu_err"]
IRQ, TEST, RESET = ["npu_irq", "--rx", "build/rx_irq.bin"], ["npu_test"], ["npu_mix", "--nocheck", "--reset-at", "200000"]
M = [  # what, file, old, new, test that must fail
    ("top: registers of the NPU at another address", T, "32'h1000_2000, 32'h0200_0000", "32'h1000_3000, 32'h0200_0000", LAYERS),
    ("top: interrupt of the NPU not connected", T, "assign meip = uart_irq || npu_irq;", "assign meip = uart_irq;", IRQ),
    ("top: interrupt of the UART not connected", T, "assign meip = uart_irq || npu_irq;", "assign meip = npu_irq;", IRQ),
    ("top: Sobel sees the answers for the NPU", T, ".nice_mem_rsp_valid(c_rsp_valid)", ".nice_mem_rsp_valid(nice_mem_rsp_valid)", MIX),
    ("top: NPU never reset", T, ".rst_n(!rst), .psel(psel[3])", ".rst_n(1'b1), .psel(psel[3])", RESET),
    ("top: NPU may use half of the RAM only", T, ".RAM_AW(RAM_AW)) u_mem", ".RAM_AW(RAM_AW - 1)) u_mem", LAYERS),
    ("driver: pixels without - 128", D, "((const uint32_t *)rgb)[i] ^ 0x80808080u", "((const uint32_t *)rgb)[i]", TEST),
    ("driver: errors not looked at", D, "return s & NPU_BAD_HEAD ? NPU_ERR_HEAD : s & NPU_BAD_MEM ? NPU_ERR_MEM : 0;", "return s & 0;", ERR),
    ("driver: does not wait for the end", D, "if ((NPU_STATUS >> 16) != (waited & 0xFFFF)) break;", "break;", TEST),
    ("driver: does not look whether there is room", D, "if ((NPU_STATUS >> 4 & 3) == 0) return NPU_FULL;", "", ERR),
    ("driver: no clear before a new start", D, "NPU_CTRL = NPU_CLEAR;", "", ERR),
    ("program: starts the NPU, then writes the image", P, "      npu_image(npu_photos[q], &in[q % 2]);\n      if ((c = npu_start(&in[q % 2], &out[q % 2]))) { printf_(\"npu_start %d: %d\\n\", q, c); return 1; }\n",
     "      if ((c = npu_start(&in[q % 2], &out[q % 2]))) { printf_(\"npu_start %d: %d\\n\", q, c); return 1; }\n      npu_image(npu_photos[q], &in[q % 2]);\n", TEST),
]
root = os.path.abspath(sys.argv[1])


def one(m):
    what, f, old, new, test = m
    t = tempfile.mkdtemp(prefix="socmut_")
    try:
        for x in ("rtl", "sim", "model", "tools", "sw", "build/npu", "build/sw"):
            shutil.copytree(os.path.join(root, x), os.path.join(t, x))
        shutil.copy(os.path.join(root, "build/rx_irq.bin"), os.path.join(t, "build"))
        p = os.path.join(t, f)
        s = open(p, encoding="utf-8").read()
        open(p, "w", encoding="utf-8").write(s.replace(old, new))
        sim = os.path.join(root, "build/sim_w3/Vsoc")
        if f.startswith("rtl"):
            b = subprocess.run(["bash", "sim/build.sh", "3"], cwd=t, capture_output=True, text=True)
            sim = os.path.join(t, "build/sim_w3/Vsoc")
        else:
            b = subprocess.run([sys.executable, "tools/build_sw.py", test[0]], cwd=t, capture_output=True, text=True)
        if b.returncode:
            return what, None, test[0], b.stdout[-200:] + b.stderr[-200:]
        r = subprocess.run([sim, "build/sw/%s.elf" % test[0], "--max", "2500000"] + test[1:], cwd=t, capture_output=True)
        out = r.stdout.decode(errors="replace").replace("\r", "")
        why = next((x for x in out.splitlines() if "in use before" in x or "WRONG" in x or "wrong" in x and " 0 bytes" not in x or "周期 " in x and "：" in x), out.strip()[-100:])
        return what, r.returncode != 0 or "in use before" in out, test[0], why
    finally:
        shutil.rmtree(t, ignore_errors=True)


for what, f, old, new, test in M:
    n = open(os.path.join(root, f), encoding="utf-8").read().count(old)
    assert n == 1 and old != new, (what, n)
if len(sys.argv) > 2:
    M = [m for m in M if sys.argv[2] in m[0]]
missed = 0
with ThreadPoolExecutor(int(os.environ.get("JOBS", 4))) as ex:
    for what, found, test, why in ex.map(one, M):
        missed += found is not True
        print("%-6s %-50s %-10s %s" % ("BUILD?" if found is None else "found" if found else "MISSED", what, test, why.replace("\n", " ")[:110]), flush=True)
print("%d errors, %d not found" % (len(M), missed))
sys.exit(missed != 0)
