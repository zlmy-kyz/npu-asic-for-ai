// npu_snoop.sv : simulation only, bound into the SoC (soc_v0 spec, "验证计划").
//   - every word the NPU writes into the RAM is told to the test bench, which puts it into the
//     RAM of the reference model as well. So the CPU can be compared instruction by
//     instruction although somebody else writes its memory.
//   - counts how often NPU and Sobel want the channel at the same time
//   - the NPU needs a reset of at least 4 cycles
import "DPI-C" function void npu_ram_write(input int unsigned addr, input int unsigned data);
import "DPI-C" function void npu_count(input int what);

module npu_snoop (
  input logic        clk, rst,
  input logic        a_req_valid, a_req_ready, a_req_read, c_req_valid,
  input logic [31:0] a_req_addr, a_req_wdata
);
  int low = 0;
  always @(posedge clk) begin
    if (!rst && a_req_valid && a_req_ready) begin
      if (!a_req_read) npu_ram_write(a_req_addr, a_req_wdata);
      npu_count(0);
    end
    if (!rst && a_req_valid && c_req_valid) npu_count(1);
    if (rst) low <= low + 1;
    else begin
      if (low != 0 && low < 4) $error("reset of the NPU only %0d cycles long", low);
      low <= 0;
    end
  end
endmodule

bind npu_mem npu_snoop u_snoop (.clk, .rst, .a_req_valid, .a_req_ready, .a_req_read, .c_req_valid, .a_req_addr, .a_req_wdata);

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
