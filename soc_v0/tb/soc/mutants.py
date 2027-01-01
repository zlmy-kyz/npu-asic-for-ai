#!/usr/bin/env python3
"""mutants.py DIR [REGEX] : does step 4 notice errors? DIR: folder made by run.sh.
First every test that is used runs without an error and must pass; if not, nothing else counts.
Then each error is put into a copy, one at a time, and the test named with it must fail for the
reason given: a program that fails for another one proves nothing. A test may take twice the
cycles it took without an error. Exit code 0: all found. JOBS = simulations at a time (16)."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
root = os.path.abspath(sys.argv[1])
T, MEM, ARB, REGS = "rtl/soc/soc.sv", "rtl/soc/npu_mem.sv", "rtl/soc/mem_arb.sv", "rtl/npu/npu_regs.sv"
D, P, LIB, START, DEMO = "sw/npu/npu.c", "sw/npu_test/main.c", "sw/common/lib.c", "sw/common/start.S", "sw/npu_demo/main.c"
OLD = ["hello", "irq_test", "echo", "sobel", "ctest", "coremark_sim", "coremark", "bootloader"]


def sim(program, *options):
    return [program], lambda d, v, limit: [v, "%s/build/sw/%s.elf" % (d, program), *options, "--max", limit]


# name: (programs, command), what must be in the output (as in run.sh), changes for this test
TESTS = {
    "npu_layers": (sim("npu_layers"), [r"^layer 11: 10 words, 0 bytes wrong"], []),
    "npu_test": (sim("npu_test"), [r"^32 photos, 0 wrong"], []),
    "npu_err": (sim("npu_err"), [r"^PASS  "], []),
    "npu_api": (sim("npu_api"), [r"^PASS  "], []),
    "npu_mix": (sim("npu_mix"), [r"^64 x 64: .* 0 words different.* 0 images wrong", r"^320 x 24: .* 0 words different.* 0 images wrong", r"limit [1-9]\d* times"], []),
    "npu_irq": (sim("npu_irq", "--rx", root + "/build/rx_irq.bin"), [r"^interrupts: ", r"nobody 0, NPU 10, UART 10, both 10; served together 10"], []),
    "reset": (sim("npu_mix", "--nocheck", "--reset-at", "200000"), [r"^320 x 24: .* 0 words different.* 0 images wrong"], []),
    "npu_reboot": (sim("npu_reboot"), [r"^irq_test: ok, its memory: ok", r"^ended 25 times"], []),
    # without the comparison the test bench does not look at the NPU when the boot program starts: does the next program notice?
    "reboot_blind": (sim("npu_reboot", "--nocheck"), [r"^irq_test: ok, its memory: ok", r"^ended 25 times"], []),
    "demo": ((["npu_demo"], lambda d, v, limit: [sys.executable, HERE + "/demo.py", v, d + "/build/sw/npu_demo.elf", root + "/build/npu", "--max", limit]), [r"^demo: 3 pictures, all right"], []),
    "board": ((["npu_leave"], lambda d, v, limit: ["/usr/bin/python3", HERE + "/board.py", d]), [r"^PASS"], []),
    "old": ((OLD, lambda d, v, limit: ["bash", HERE + "/old.sh", d, root + "/plain"]), [r"^the same bytes"], []),
    # an NPU that never ends a clear
    "stuck": (sim("npu_stuck", "--nocheck"), [r"^npu_init: -5 after", r"^end of the program: boot program after 100\d\d\d cycles"],
              [(REGS, "assign rst_go = clearing && (quiet || rst_cnt != '0);", "assign rst_go = 1'b0;")]),
}
OVER = r"周期 \d+：超过周期上限"
LEAVE = "NPU_CTRL = 8; for (uint32_t t = csr_read(mcycle); (NPU_CTRL & 8) && csr_read(mcycle) - t < 100000;) ;"
NOT_CLEARED = r"the boot program starts and the NPU is not cleared"
IMAGE, START_IT = "      npu_image(npu_photos[q], &in[q % 2]);\n", "      if ((c = npu_start(&in[q % 2], &out[q % 2]))) { printf_(\"npu_start %d: %d\\n\", q, c); return 1; }\n"
M = [  # what, [(file, old, new)], test that must fail, why
    ("top: registers of the NPU at another address", [(T, "32'h1000_2000, 32'h0200_0000", "32'h1000_3000, 32'h0200_0000")], "npu_layers", r"tohost=0x3"),       # npu_start(): no room
    ("top: registers of the NPU only once", [(T, ".MASK({32'hFFFF_F000,", ".MASK({32'hFFFF_FF00,")], "npu_api", r"registers again every 256 bytes: WRONG"),
    ("top: NPU also answers at 0x10003000", [(T, ".MASK({32'hFFFF_F000,", ".MASK({32'hFFFF_E000,")], "npu_api", r"other addresses read 0: WRONG\nother addresses: a write does nothing: WRONG"),
    ("top: interrupt of the NPU not connected", [(T, "assign meip = uart_irq || npu_irq;", "assign meip = uart_irq;")], "npu_irq", r"nobody 0, NPU 0, UART 10, both 10;"),
    ("top: interrupt of the UART not connected", [(T, "assign meip = uart_irq || npu_irq;", "assign meip = npu_irq;")], "npu_irq", r"nobody 0, NPU 10, UART 0, both 10;"),
    ("top: interrupts xor instead of or", [(T, "assign meip = uart_irq || npu_irq;", "assign meip = uart_irq ^ npu_irq;")], "npu_irq", r"nobody 0, NPU 10, UART 10, both 0;"),
    ("top: Sobel sees the answers for the NPU", [(T, ".nice_mem_rsp_valid(c_rsp_valid)", ".nice_mem_rsp_valid(nice_mem_rsp_valid)")], "npu_mix", r"不同：参考"),
    ("top: NPU never reset", [(T, ".rst_n(!rst), .psel(psel[3])", ".rst_n(1'b1), .psel(psel[3])")], "reset", r"in use before"),
    ("top: NPU may use half of the RAM only", [(T, ".RAM_AW(RAM_AW)) u_mem", ".RAM_AW(RAM_AW - 1)) u_mem")], "npu_layers", r"layer \d+: (does not stop|no dump), status \w*[89a-f]\b"),
    ("npu_mem: 1024 requests in a row allowed", [(MEM, "parameter int          TURN     = 32 ", "parameter int          TURN     = 1024 ")], "npu_mix", r"SOBEL: 33 requests in a row and the other one waits"),
    ("arbiter: NPU keeps the channel for 8 cycles more", [
        (ARB, "if (other_valid && !nice_mem_req_valid && fly == '0) begin", "if (other_valid && !nice_mem_req_valid && fly == '0 && (!own || stop || &idle)) begin"),
        (ARB, "  assign own_valid   =", "  logic [2:0]    idle;\n  always_ff @(posedge clk) idle <= rst || nice_mem_req_valid || fly != '0 ? '0 : idle + 3'(!(&idle));\n  assign own_valid   =")],
     "npu_mix", r"NPU keeps the channel"),
    # the program does not look at these bytes; the reference model has them from the port of the NPU
    ("npu_mem: writes something else beside the scores", [(MEM, "half ? m_wdata[63:32] : m_wdata[31:0]", "half ? m_wdata[63:32] ^ 32'h100 : m_wdata[31:0]")], "npu_err", r"^PASS\n(?s:.*)结束后 RAM 不同"),
    ("driver: pixels without - 128", [(D, "((const uint32_t *)rgb)[i] ^ 0x80808080u", "((const uint32_t *)rgb)[i]")], "npu_test", r"^32 photos, [1-9]\d* wrong"),
    ("driver: odd address, pixels without - 128", [(D, "= rgb[i] ^ 0x80;", "= rgb[i];")], "npu_api", r"address \+ 0: ok\n.*address \+ 1: WRONG"),
    ("driver: errors not looked at", [(D, "return s & NPU_BAD_HEAD ? NPU_ERR_HEAD : s & NPU_BAD_MEM ? NPU_ERR_MEM : 0;", "return s & 0;")], "npu_err", r"outside, 00000000\n(?s:.*)" + OVER),
    ("driver: does not wait for the end", [(D, "if ((NPU_STATUS >> 16) != (waited & 0xFFFF)) break;", "break;")], "npu_test", r"^photo 0: wrong"),
    ("driver: waits for ever", [(D, "    if (csr_read(mcycle) - t > npu_limit) return NPU_TIMEOUT;\n  }\n  waited++", "  }\n  waited++")], "npu_api", r"the image never ends: (?!gives up|WRONG)(?s:.*)" + OVER),
    ("driver: npu_init waits for ever", [(D, "if (csr_read(mcycle) - t > npu_limit) return NPU_TIMEOUT;\n  waited = 0;", ";\n  waited = 0;")], "stuck", r"^npu_init: (?!-)(?s:.*)" + OVER),
    ("driver: does not look whether there is room", [(D, "if ((NPU_STATUS >> 4 & 3) == 0) return NPU_FULL;", "")], "npu_err", r"third image refused: WRONG"),
    ("driver: no clear before a new start", [(D, "NPU_CTRL = NPU_CLEAR;", "")], "npu_err", r"  image: WRONG"),
    ("driver: npu_init leaves STOP on", [(D, "  NPU_STOP = 0; ", "  ")], "npu_api", r"npu_init after STOP was on: WRONG"),
    ("driver: npu_init leaves IMG_BUF as it is", [(D, "  NPU_IMG_BUF = NPU_BUF(2048, 384);", "")], "npu_api", r"npu_init after STOP was on: ok\nnpu_init after IMG_BUF was changed: WRONG"),
    ("driver: npu_init leaves RES_BUF as it is", [(D, "  NPU_RES_BUF = NPU_BUF(3056, 10);", "")], "npu_api", r"npu_init after IMG_BUF was changed: ok\nnpu_init after RES_BUF was changed: WRONG"),
    ("driver: npu_class finds the worst", [(D, "score > result", "score < result")], "npu_api", r"npu_class: WRONG"),
    ("driver: npu_class does not look at the last one", [(D, "i < 10; i++) if (result", "i < 9; i++) if (result")], "npu_api", r"npu_class: WRONG"),
    ("program: starts the NPU, then writes the image", [(P, IMAGE + START_IT, START_IT + IMAGE)], "npu_test", r"^32 photos, [1-9]\d* wrong"),
    ("demo: does not wait for the NPU", [(DEMO, "    if (!c) c = npu_wait();\n", "")], "demo", r"^picture 0: .*WRONG"),
    # the end of a program
    ("end: NPU not cleared", [(LIB, "npu_leave(); ((void", "((void")], "npu_reboot", r"ends in a trap\n(?s:.*)" + NOT_CLEARED),
    ("end: NPU not cleared, seen by the next program", [(LIB, "npu_leave(); ((void", "((void")], "reboot_blind", r"next program: irq_test(?!\s+timer)(?s:.*)" + OVER),
    ("end: NPU not cleared, whole board", [(LIB, "npu_leave(); ((void", "((void")], "board", r"^ok   leave_trap\n(?s:.*)^BAD  irq_test"),
    ("end: interrupt off, but the image goes on", [(LIB, LEAVE, "NPU_CTRL = 0;")], "reboot_blind", r"its memory: WRONG, written by the NPU"),
    ("end: does not wait for the burst under way", [(LIB, LEAVE, "NPU_CTRL = 8;")], "npu_reboot", NOT_CLEARED),
    ("end: waits for ever", [(LIB, " && csr_read(mcycle) - t < 100000;) ;", ";) ;")], "stuck", r"^end of the program: (?!boot)(?s:.*)" + OVER),
    ("end: main() returns past sys_reboot()", [(START, "    j     sys_reboot\n", "    csrw  mie, x0\n    li    t0, 0x8003F000\n    jr    t0\n")], "npu_reboot", r"^ended 25 times(?s:.*)" + NOT_CLEARED),
    ("end: main() returns past sys_reboot(), whole board", [(START, "    j     sys_reboot\n", "    csrw  mie, x0\n    li    t0, 0x8003F000\n    jr    t0\n")], "board", r"^ok   irq_test\n(?s:.*)^ok   leave_return\n(?s:.*)^BAD  irq_test"),
    ("end: old programs changed as well", [(LIB, "#ifdef WITH_NPU", "#if 1")], "old", r"^coremark_sim: DIFFERENT"),
]
for what, edits, test, why in M:
    for f, a, b in edits:
        n = open(os.path.join(root, f), encoding="utf-8").read().count(a)
        assert n == 1 and a != b, (what, a, n)
if len(sys.argv) > 2:
    M = [m for m in M if re.search(sys.argv[2], m[0])]
tmp = tempfile.mkdtemp(prefix="socmut_")
pool, builds, built, lock = ThreadPoolExecutor(int(os.environ.get("JOBS", 16))), threading.Semaphore(4), {}, threading.Lock()


def change(d, edits):
    for f, a, b in edits:
        s = open(os.path.join(d, f), encoding="utf-8").read()
        open(os.path.join(d, f), "w", encoding="utf-8").write(s.replace(a, b))


def simulator(edits):                       # the same RTL is built only once
    if not edits:
        return root + "/build/sim_w3/Vsoc"
    key = repr(edits)
    with lock:
        mine = key not in built
        e = built.setdefault(key, [threading.Event(), None])
    if not mine:
        e[0].wait()
        return e[1]
    d = tempfile.mkdtemp(dir=tmp)
    for x in ("rtl", "sim", "model"):
        shutil.copytree(os.path.join(root, x), os.path.join(d, x))
    change(d, edits)
    with builds:
        r = subprocess.run("sed -i 's/\"$(nproc)\"/6/' sim/build.sh; bash sim/build.sh 3", shell=True, cwd=d, capture_output=True, text=True)
    e[1] = None if r.returncode else d + "/build/sim_w3/Vsoc"
    if r.returncode:
        print(r.stdout[-300:] + r.stderr[-300:])
    e[0].set()
    return e[1]


def run(test, edits, limit):                # passed or not (None: not built), output
    (programs, command), must, always = TESTS[test]
    edits = always + edits
    v, d = simulator([e for e in edits if e[0].startswith("rtl")]), root
    if not v:
        return None, ""
    if any(e[0].startswith("sw") for e in edits):
        d = tempfile.mkdtemp(dir=tmp)
        for x in ("sw", "tools"):
            shutil.copytree(os.path.join(root, x), os.path.join(d, x))
        os.makedirs(d + "/build")
        for x in ("npu", "board"):
            os.symlink(os.path.join(root, "build", x), os.path.join(d, "build", x))
        shutil.copytree(root + "/build/sw", d + "/build/sw")
        change(d, [e for e in edits if e[0].startswith("sw")])
        for p in programs:
            os.remove("%s/build/sw/%s.bin" % (d, p))
        r = subprocess.run([sys.executable, "tools/build_sw.py"] + programs, cwd=d, capture_output=True, text=True)
        if r.returncode:
            return None, r.stderr[-300:]
    r = subprocess.run(command(d, v, str(limit)), capture_output=True)
    out = (r.stdout + b"\n" + r.stderr).decode(errors="replace").replace("\r", "")
    return r.returncode == 0 and all(re.search(x, out, re.M) for x in must) and "in use before" not in out, out


def one(m):
    what, edits, test, why = m
    ok, out = run(test, edits, limits[test])
    if ok is None:
        return what, "BUILD?", test, out
    hit = re.search(why, out, re.M)
    text = hit.group(0).strip().splitlines()[-1] if hit else " ".join(x for x in out.splitlines() if re.search("周期 |WRONG|wrong|BAD|in use", x))[-150:]
    return what, "MISSED" if ok else "found" if hit else "OTHER REASON", test, text


bad, limits = 0, {}
try:
    used = [t for t in TESTS if any(t == m[2] for m in M)]
    for t, (ok, out) in zip(used, pool.map(lambda t: run(t, [], 200000000), used)):
        cycles = re.findall(r"周期 (\d+)  指令", out)
        limits[t] = 2 * int(cycles[-1]) if cycles else 20000000
        print("%-6s without an error: %-12s %s" % ("ok" if ok else "BAD", t, "%s cycles" % cycles[-1] if cycles else ""), flush=True)
        if not ok:
            print(out[-600:])
        bad += not ok
    if bad:
        print("%d tests fail without an error, so they prove nothing: FAILED" % bad)
        sys.exit(2)
    for what, result, test, why in pool.map(one, M):
        bad += result != "found"
        print("%-6s %-52s %-12s %s" % (result, what, test, why.replace("\n", " ")[:120]), flush=True)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("%d errors, %d not found" % (len(M), bad))
sys.exit(bad != 0)
