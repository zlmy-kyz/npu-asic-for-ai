// tb_buf.sv : the buffer connected to the real array (array_v0/rtl). Everything
// else (DMA, controller, post-processing) is played by the cocotb testbench.
// The requests of one port are packed into one vector: one write per port and
// cycle keeps the simulation fast.
module tb_buf #(
  parameter int WB = 2
)(
  input  logic         clk,
  input  logic         rst_n,
  input  logic [16:0]  h_ctl,       // {valid, we, sel, addr[13:0]}
  input  logic [63:0]  h_wdata,
  input  logic [13:0]  ar_ctl,      // {valid, pad, addr[11:0]}
  input  logic [7:0]   pad_val,
  input  logic [20:0]  it_ctl,      // {valid, par, first, last, al[2:0], addr[13:0]}
  input  logic [12:0]  pr_ctl,      // {valid, addr[11:0]}
  input  logic [12:0]  pw_ctl,      // {valid, addr[11:0]}
  input  logic [63:0]  pw_data,
  // {out_valid, h_ready, h_rvalid, pr_rvalid, par_valid, in_valid, in_first, in_last}
  output logic [7:0]   flags,
  output logic [63:0]  in_a,
  output logic [63:0]  in_b,
  output logic [63:0]  h_rdata,
  output logic [63:0]  pr_rdata,
  output logic [2:0]   out_row,
  output logic [255:0] out_c
);
  logic out_valid, h_ready, h_rvalid, pr_rvalid, par_valid, in_valid, in_first, in_last;
  assign flags = {out_valid, h_ready, h_rvalid, pr_rvalid, par_valid, in_valid, in_first, in_last};

  npu_buf #(.WB(WB)) u_buf (
    .clk, .rst_n,
    .h_valid (h_ctl[16]),
    .h_ready,
    .h_we    (h_ctl[15]),
    .h_sel   (h_ctl[14]),
    .h_addr  (h_ctl[13:0]),
    .h_wdata, .h_rvalid, .h_rdata,
    .ar_valid(ar_ctl[13]),
    .ar_pad  (ar_ctl[12]),
    .ar_addr (ar_ctl[11:0]),
    .pad_val,
    .it_valid(it_ctl[20]),
    .it_par  (it_ctl[19]),
    .it_first(it_ctl[18]),
    .it_last (it_ctl[17]),
    .it_al   (it_ctl[16:14]),
    .it_addr (it_ctl[9+$clog2(WB):0]),
    .in_a, .in_b, .in_valid, .in_first, .in_last, .par_valid,
    .pr_valid(pr_ctl[12]),
    .pr_addr (pr_ctl[11:0]),
    .pr_rvalid, .pr_rdata,
    .pw_valid(pw_ctl[12]),
    .pw_addr (pw_ctl[11:0]),
    .pw_data
  );

  pe_array #(.N(8)) u_array (
    .clk, .rst_n,
    .in_a, .in_b, .in_valid, .in_first, .in_last,
    .out_valid, .out_row, .out_c
  );
endmodule
