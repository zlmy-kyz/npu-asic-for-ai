#!/usr/bin/env python3
"""mutants.py DIR [REGEX] : does step 4 notice errors? DIR: folder made by run.sh. JOBS = simulations
at a time (16). Exit code 0: all found.
The program is soc_v0/tb/soc/mutants.py (tests, limits, how a result is judged), only the table of
errors is another one: those of the RTL again, as they look with two clocks, and new ones for what
only the whole system can show about npu_cdc. The errors in the software are not repeated, the
software is the same. What npu_cdc does by itself: tb/ncdc/mutants.py."""
import pathlib, sys
V0 = pathlib.Path(__file__).resolve().parents[3] / "soc_v0/tb/soc/mutants.py"
TABLE = r'''
CDC = "rtl/soc/npu_cdc.sv"
M = [  # what, [(file, old, new)], test that must fail, why
    ("top: registers of the NPU at another address", [(T, "32'h1000_2000, 32'h0200_0000", "32'h1000_3000, 32'h0200_0000")], "npu_layers", r"tohost=0x3"),
    ("top: registers of the NPU only once", [(T, ".MASK({32'hFFFF_F000,", ".MASK({32'hFFFF_FF00,")], "npu_api", r"registers again every 256 bytes: WRONG"),
    ("top: NPU also answers at 0x10003000", [(T, ".MASK({32'hFFFF_F000,", ".MASK({32'hFFFF_E000,")], "npu_api", r"other addresses read 0: WRONG\nother addresses: a write does nothing: WRONG"),
    ("top: interrupt of the NPU not connected", [(T, "assign meip = uart_irq || npu_irq;", "assign meip = uart_irq;")], "npu_irq", r"nobody 0, NPU 0, UART 10, both 10;"),
    ("top: interrupt of the UART not connected", [(T, "assign meip = uart_irq || npu_irq;", "assign meip = npu_irq;")], "npu_irq", r"nobody 0, NPU 10, UART 0, both 10;"),
    ("top: interrupts xor instead of or", [(T, "assign meip = uart_irq || npu_irq;", "assign meip = uart_irq ^ npu_irq;")], "npu_irq", r"nobody 0, NPU 10, UART 10, both 0;"),
    ("top: Sobel sees the answers for the NPU", [(T, ".nice_mem_rsp_valid(c_rsp_valid)", ".nice_mem_rsp_valid(nice_mem_rsp_valid)")], "npu_mix", r"不同：参考"),
    ("top: NPU and npu_cdc never reset", [(T, "rst_cdc <= rst;", "rst_cdc <= 1'b0;")], "reset", r"in use before"),
    ("top: NPU may use half of the RAM only", [(T, ".RAM_AW(RAM_AW)) u_mem", ".RAM_AW(RAM_AW - 1)) u_mem")], "npu_layers", r"layer \d+: (does not stop|no dump), status \w*[89a-f]\b"),
    ("top: npu_top on the clock of the CPU", [(T, "npu_top u_npu (.clk(clk_npu)", "npu_top u_npu (.clk(clk)")], "npu_layers", r"does not stop|no dump|wrong|" + OVER),
    ("top: npu_cdc thinks the NPU has the clock of the CPU", [(T, ".rst(rst_cdc), .clk_npu,", ".rst(rst_cdc), .clk_npu(clk),")], "npu_layers", r"the FIFO for read data is full"),
    ("npu_mem: 1024 requests in a row allowed", [(MEM, "parameter int          TURN     = 32 ", "parameter int          TURN     = 1024 ")], "npu_mix", r"SOBEL: 33 requests in a row and the other one waits"),
    # the reference model has these bytes from the port of the NPU, on its own clock: an error on the way to npu_mem shows
    ("npu_cdc: one bit wrong beside the scores", [(CDC, ".r_data(m_wdata)", ".r_data(w_x)"), (CDC, "  // ---- reset ----\n", "  logic [63:0] w_x; assign m_wdata = w_x ^ 64'h100;\n")], "npu_err", r"^PASS\n(?s:.*)结束后 RAM 不同"),
    ("npu_cdc: the interrupt goes off 40 cycles late", [(CDC, ".d(n_irq), .q(irq)", ".d(n_irq), .q(i_x)"), (CDC, "  // ---- reset ----\n", "  logic i_x; logic [39:0] i_q; always_ff @(posedge clk_cpu) i_q <= {i_q[38:0], i_x}; assign irq = i_x || i_q != '0;\n")], "npu_irq", r"nobody [1-9]"),
    ("npu_cdc: the write to RES_ADDR arrives twice", [(CDC, "  assign pready = a_done;", "  logic two; assign pready = a_done && (two || !(pwrite && paddr == 8'h10));\n  always_ff @(posedge clk_cpu) if (rst) two <= 1'b0; else if (a_done) two <= !pready;")], "npu_test", r"^32 photos, [1-9]\d* wrong|npu_start|" + OVER),
]
'''
s = V0.read_text(encoding="utf-8")
a, b = s.index("M = [  # what"), s.index("for what, edits, test, why in M:")
__file__ = str(V0)                          # it looks for demo.py and the others next to itself
exec(compile(s[:a] + TABLE + s[b:], str(V0), "exec"))
