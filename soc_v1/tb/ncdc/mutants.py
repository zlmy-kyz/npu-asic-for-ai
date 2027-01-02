#!/usr/bin/env python3
"""mutants.py OUT : errors put into npu_cdc on purpose, M2, M3 and M4 have to report each of them and
for the right reason. OUT: folder in the file system of WSL, made if needed. JOBS = how many at once.
The numbers are those of the spec, "故意改错"; letters are extra ones. Exit code 0: all caught."""
import pathlib, subprocess, sys
here = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(here.parent))
import mutate
N = 'npu_cdc.sv'
TOP = '  // ---- reset ----\n'                      # declarations go here, before their first use
DONE_V, DONE_D = '.d_valid(n_wdone)', 'assign n_werr = n_wdone && n_err;'
# name, what, [(file, old, new)], what has to be reported
M = [
 ('4',  'm_rerr does not go along with its word',
  [(N, TOP, 'logic rerr_x; always_ff @(posedge clk_npu) n_rerr <= rerr_x;\n'), (N, '.r_data({n_rerr, n_rdata})', '.r_data({rerr_x, n_rdata})')], r'm_rerr is'),
 ('8',  'm_wdone goes straight across',
  [(N, TOP, 'logic wd_x; assign n_wdone = m_wdone;\n'), (N, DONE_V, '.d_valid(wd_x)')], r'the NPU waits for ever|m_wdone at the wrong time|m_werr is'),
 ('9',  'm_wdone is two cycles long at the NPU',
  [(N, TOP, 'logic wd_x, wd_q; always_ff @(posedge clk_npu) wd_q <= wd_x; assign n_wdone = wd_x || wd_q;\n'), (N, DONE_V, '.d_valid(wd_x)')], r'm_wdone at the wrong time, or twice'),
 ('10', 'm_werr does not arrive',
  [(N, DONE_D, "assign n_werr = 1'b0; wire unused_x = n_err;")], r'm_werr is 0'),
 ('11', 'the access is answered before the NPU has done it',
  [(N, '  assign pready = a_done;', "  logic given; assign pready = penable && asked && !given;\n  always_ff @(posedge clk_cpu) if (rst || a_done) given <= 1'b0; else if (pready) given <= 1'b1;")], r'rule 5: 0 accesses arrived, 1 were made'),
 ('12', 'the answer does not wait for the interrupt line',
  [(N, '.d_ready(after[1])', '.d_ready(n_penable && n_pready)'), (N, '.d_ret(n_rd)', '.d_ret(n_prdata)')], r'rule 4'),
 ('13', 'the half of the CPU does not wait for the NPU after rst',
  [(N, '.d(n_rst_n), .q(c_up)', ".d(1'b1), .q(c_up)")], r'the half of the CPU is back before the NPU'),
 ('14', 'the NPU has less than 4 cycles of reset',
  [(N, 'h_rst_n <= n_hold[6];', "h_rst_n <= 1'b1;"), (N, 'n_rst_n <= n_hold[7];', "n_rst_n <= 1'b1;")], r'the NPU had only [0-3] cycles of reset'),
 ('15', 'the half of the NPU is reset when the power comes on, not while it runs',
  [(N, TOP, "logic up_x = 1'b0, rst_x; assign rst_x = rst && !up_x; always_ff @(posedge clk_npu) if (n_rst_n) up_x <= 1'b1;\n"),
   (N, 'u_n_up (.clk(clk_npu), .rst_n(!rst)', 'u_n_up (.clk(clk_npu), .rst_n(!rst_x)'), (N, 'always_ff @(posedge clk_npu or posedge rst)\n    if (rst) begin', 'always_ff @(posedge clk_npu or posedge rst_x)\n    if (rst_x) begin')],
  r'rst does not stop both halves at once'),
 ('a',  'every access to the registers is done twice',
  [(N, '  assign pready = a_done;', "  logic two; assign pready = a_done && two;\n  always_ff @(posedge clk_cpu) if (rst) two <= 1'b0; else if (a_done) two <= !two;")], r'rule 5: 2 accesses arrived, 1 were made'),
 ('b',  'the handshake of the requests is reset on one side only',
  [(N, '.d_clk(clk_cpu), .d_rst_n(c_rst_n), .d_valid(m_req_valid)', ".d_clk(clk_cpu), .d_rst_n(1'b1), .d_valid(m_req_valid)")], r'a burst that the NPU did not ask for'),
 ('c',  'the FIFO for read data holds 8 words only',
  [(N, 'cdc_fifo #(.W(65)) u_rd', 'cdc_fifo #(.W(65), .AW(3)) u_rd')], r'rule 1: the FIFO for read data is full'),
 ('d',  'the read data of a register is taken in the setup cycle',
  [(N, 'if (n_penable && n_pready) n_rd <= n_prdata;', 'if (n_psel && !n_penable) n_rd <= n_prdata;')], r'read back|the handler reads the wrong cause'),
]
SOC = pathlib.Path(sys.argv[1]) / 'soc'
if not SOC.exists():
    SOC.parent.mkdir(parents=True, exist_ok=True); subprocess.run(['bash', str(here.parents[2] / 'soc_v0/setup.sh'), str(SOC)], check=True, stdout=subprocess.DEVNULL)
mutate.end(len(M), mutate.run_all(sys.argv[1], here / 'run.sh', '5000', M, {'SOC': str(SOC)}))
