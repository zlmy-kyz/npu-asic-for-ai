// npu_snoop.sv : simulation only, bound into the SoC (soc_v1 spec, "仿真平台要改两处"). The one of
// soc_v0, divided between the two clocks.
//   - every word the NPU writes into the RAM is told to the test bench, which puts it into the
//     RAM of the reference model as well. So the CPU can be compared instruction by
//     instruction although somebody else writes its memory. The words are taken at the port of
//     npu_top, on clk_npu: if npu_cdc or npu_mem make something else of them, the RAMs differ.
//   - the rules for taking turns on the memory channel ("和 Sobel 轮流"). Seen from the requests
//     only, nothing of the arbiter is used.
//   - the NPU needs a reset of at least 4 cycles of its own clock
//   - neither FIFO of npu_cdc is ever in the way (rule 1)
//   - tells the test bench when the NPU is at rest (npu_at_rest)
import "DPI-C" function void npu_ram_write(input int unsigned addr, input int unsigned data);
import "DPI-C" function void npu_count(input int what);
import "DPI-C" function void npu_most(input int what, input int value);
import "DPI-C" function void npu_rest(input int yes);
import "DPI-C" function int cdc_window();

module npu_snoop (
  input logic        clk, rst,
  input logic        a_req_valid, a_req_ready, a_req_read, a_rsp_valid, a_rsp_ready,
  input logic        c_req_valid, c_req_ready, c_req_read, c_rsp_valid, c_rsp_ready
);
  localparam int LIMIT = 32;                // requests in a row while the other one waits
  typedef enum {NOBODY, NPU, SOBEL} who_t;
  who_t last = NOBODY, due = NOBODY;        // who had the last request; who must have the next one
  int   fly = 0, row = 0;                   // reads without an answer; requests in a row while the other one waits
  logic more = 0;                           // the Sobel has wanted to go on ever since its last request
  logic a_go, c_go;
  assign a_go = a_req_valid && a_req_ready;
  assign c_go = c_req_valid && c_req_ready;

  always @(posedge clk) begin
    if (rst) begin
      last <= NOBODY;
      due  <= NOBODY;
      fly  <= 0;
      row  <= 0;
      more <= 0;
    end else begin
      if (a_go) npu_count(0);
      if (a_req_valid && c_req_valid) npu_count(1);

      // ---- taking turns ----
      fly <= fly + int'(a_go && a_req_read) + int'(c_go && c_req_read) - int'(a_rsp_valid && a_rsp_ready) - int'(c_rsp_valid && c_rsp_ready);
      if (a_go || c_go) begin
        automatic who_t me = a_go ? NPU : SOBEL;
        automatic int   n  = (a_go ? c_req_valid : a_req_valid) ? (me == last ? row : 0) + 1 : 0;
        if (a_go && c_go) $error("NPU and Sobel have the channel at the same time");
        if (me != last && last != NOBODY && fly != 0) $error("the channel changes hands with %0d reads under way", fly);
        if (n > LIMIT) $error("%s: %0d requests in a row and the other one waits", me.name(), n);
        if (due != NOBODY && due != me) $error("%s keeps the channel, it had nothing to do and the other one waited", me.name());
        if (a_go && last == SOBEL && more && c_req_valid) npu_count(2);
        npu_most(a_go ? 1 : 0, n);
        row  <= n;
        last <= me;
        due  <= NOBODY;
      end else if (fly == 0 && a_req_valid != c_req_valid)       // only one wants it, and it is free
        due <= a_req_valid ? (last == SOBEL ? NPU : NOBODY) : (last == NPU ? SOBEL : NOBODY);
      more <= c_go || (more && c_req_valid);
    end
  end
endmodule

bind npu_mem npu_snoop u_snoop (.clk, .rst, .a_req_valid, .a_req_ready, .a_req_read, .a_rsp_valid, .a_rsp_ready,
  .c_req_valid, .c_req_ready, .c_req_read, .c_rsp_valid, .c_rsp_ready);

// at the port of the NPU, on its clock
module npu_port (
  input logic        clk, rst_n,
  input logic        m_req_valid, m_req_ready, m_wvalid, m_wready,
  input logic [31:0] m_req_addr,
  input logic [63:0] m_wdata
);
  int low = 0;
  logic [31:0] w_addr;                      // next word of the burst
  logic up = 0;                             // there was a reset. With XSEED the registers are anything before
  always @(posedge clk) begin
    if (!rst_n) begin
      low <= low + 1;
      up  <= 1;
    end else if (up) begin
      if (low != 0 && low < 4) $error("reset of the NPU only %0d cycles long", low);
      low <= 0;
      if (m_req_valid && m_req_ready) w_addr <= {m_req_addr[31:3], 3'd0};
      else if (m_wvalid && m_wready) begin
        if (w_addr >= 32'h8000_0000 && w_addr < 32'h8004_0000) begin
          npu_ram_write(w_addr, m_wdata[31:0]);
          npu_ram_write(w_addr + 32'd4, m_wdata[63:32]);
        end
        w_addr <= w_addr + 32'd8;
      end
      if (m_wvalid && !m_wready) $error("the FIFO for write data is full");
    end
  end
endmodule

bind npu_top npu_port u_port (.clk, .rst_n, .m_req_valid, .m_req_ready, .m_wvalid, .m_wready, .m_req_addr, .m_wdata);

module npu_rd_fifo (input logic clk, rst, m_rvalid, m_rready);
  always @(posedge clk) if (!rst && m_rvalid && !m_rready) $error("the FIFO for read data is full");
endmodule

bind npu_mem npu_rd_fifo u_rd_fifo (.clk, .rst, .m_rvalid, .m_rready);

// how late a signal may come to the other clock, see cdc_sync_rand.sv
module npu_window ();
  initial cdc_tb::win = cdc_window();
endmodule

bind npu_cdc npu_window u_window ();

// CTRL, STATUS and IRQ read as after a reset: nothing runs, nothing is queued, no interrupt
module npu_at_rest (input logic clk, rst_n, run, irq_on, clearing, busy, dumping, irq, input logic [1:0] job_room, input logic [3:0] cause);
  logic rest, was = 1;
  assign rest = rst_n && !run && !irq_on && !clearing && !busy && !dumping && !irq && job_room == 2'd2 && cause == '0;
  always @(posedge clk) if (rest != was) begin
    npu_rest(int'(rest));
    was <= rest;
  end
endmodule

bind npu_regs npu_at_rest u_rest (.clk, .rst_n, .run, .irq_on, .clearing, .busy, .dumping, .irq, .job_room, .cause);

// The core counts on registers that are 0 at power-up, as in the FPGA: without that it writes
// once into the RAM and into its register file at the very first clock edge, before the reset
// works. With random start values (XSEED) the test bench therefore loads the RAM after the
// reset, and here x0 is made 0 again. Nothing of the NPU is touched.
module zero_x0 import rv_pkg::*; (input logic clk);
  int n = 0;
  always @(posedge clk) if (n < 5) n <= n + 1;
  for (genvar w = 0; w < W; w++) begin : g_c
    for (genvar r = 0; r < 2*W; r++) begin : g_a
      always @(negedge clk) if (n == 3) regfile.g_w[w].g_r[r].mem[0] = '0;
    end
    for (genvar v = 0; v < W; v++) if (v != w) begin : g_b
      always @(negedge clk) if (n == 3) regfile.g_w[w].g_v[v].g_o.mem[0] = '0;
    end
  end
endmodule

bind regfile zero_x0 u_zero (.clk);
