// tb_sys.sv : buffer (buffer_v0) + array (array_v0) + npu_pp, with +define+CTRL also
// the real controller. The DMA, and without CTRL the controller, are played from the
// records of sys_trace.py, one record per cycle. Everything the array multiplies and
// the post-processing adds has been in the real SRAMs, and the results of a layer are
// the input of the next one. With CTRL the trace only gives the DMA requests and
// messages, and all outputs of the controller are compared with it in every cycle.
// Run with +vec=FILE; the last line says PASS or FAIL.
module tb_sys;
  logic clk = 1'b0;
  always #5 clk = !clk;

  logic [639:0]      r = '0;                // byte i of the record is r[8*i +: 8]
  logic              rst_n = 1'b1;
  logic              h_ready, h_rvalid, in_valid, in_first, in_last, par_valid, pr_rvalid;
  logic              out_valid, sr_req, pw_valid;
  logic [63:0]       h_rdata, in_a, in_b, pr_rdata, pw_data;
  logic [2:0]        out_row;
  logic [255:0]      out_c;
  logic [159:0]      cfg;
  logic              ar_valid, ar_pad, it_valid, it_par, it_first, it_last, pr_valid, par_we;
  logic [11:0]       ar_addr, pr_addr, pw_addr;
  logic [7:0]        pad_val;
  logic [2:0]        it_al;
  logic [10:0]       it_addr;

`ifdef CTRL
  ctrl_dut #(.WB(2)) u_ctrl (
    .clk, .rst_n, .r, .par_valid, .in_a, .sr_req, .pw_valid,
    .ar_valid, .ar_pad, .ar_addr, .pad_val, .it_valid, .it_par, .it_first, .it_last, .it_al, .it_addr,
    .pr_valid, .pr_addr, .pw_addr, .par_we, .cfg);
`else
  assign {pr_valid, it_last, it_first, it_par, it_valid, ar_pad, ar_valid} = r[7:1];
  assign {par_we, ar_addr, pad_val} = {r[11], r[8*2 +: 12], r[8*4 +: 8]};
  assign {it_al, it_addr}  = {r[8*5 +: 3], r[8*6 +: 11]};
  assign {pr_addr, pw_addr, cfg} = {r[8*8 +: 12], r[8*10 +: 12], r[8*38 +: 160]};
`endif

  npu_buf #(.WB(2)) u_buf (
    .clk, .rst_n,
    .h_valid(r[8]), .h_ready, .h_we(r[9]), .h_sel(r[10]), .h_addr(r[8*12 +: 14]), .h_wdata(r[8*14 +: 64]),
    .h_rvalid, .h_rdata,
    .ar_valid, .ar_pad, .ar_addr, .pad_val, .it_valid, .it_par, .it_first, .it_last, .it_al, .it_addr,
    .in_a, .in_b, .in_valid, .in_first, .in_last, .par_valid,
    .pr_valid, .pr_addr, .pr_rvalid, .pr_rdata, .pw_valid, .pw_addr, .pw_data);

  pe_array #(.N(8)) u_array (
    .clk, .rst_n, .in_a, .in_b, .in_valid, .in_first, .in_last, .out_valid, .out_row, .out_c);

  npu_pp u_pp (
    .clk, .rst_n, .out_valid, .out_row, .out_c, .par_we, .in_a,
    .cfg_ch_step(cfg[11:0]), .cfg_pool(cfg[16]), .cfg_add(cfg[17]), .cfg_old_big(cfg[18]),
    .cfg_zp_out(cfg[31:24]), .cfg_lo(cfg[39:32]), .cfg_hi(cfg[47:40]), .cfg_zp_old(cfg[55:48]),
    .cfg_zp_sum(cfg[63:56]), .cfg_sum_lo(cfg[71:64]), .cfg_sum_hi(cfg[79:72]),
    .cfg_m_in(cfg[110:80]), .cfg_m_sum(cfg[142:112]), .cfg_s_in(cfg[148:144]), .cfg_s_sum(cfg[156:152]),
    .sr_req, .pr_rvalid, .pr_rdata, .pw_valid, .pw_data);

  string file;
  int    fd, cyc = 0, err = 0, words = 0, sva;
  logic  known = 1'b0;                      // after the first reset cycle

  function automatic void bad(string what);
    err++;
    if (err <= 3) $display("cycle %0d: %s", cyc, what);
  endfunction

  initial begin
    if (!$value$plusargs("vec=%s", file)) $fatal(1, "+vec=FILE is missing");
    fd = $fopen(file, "rb");
    if (fd == 0) $fatal(1, "cannot open %s", file);
    forever begin
      logic [639:0] n;
      logic         was_reset;
      @(negedge clk);
      was_reset = !rst_n;
      if ($fread(n, fd) != 80) break;
      if (known && (n[0] || was_reset)) begin           // the outputs before a reset belong to nobody
`ifdef CTRL
        u_ctrl.check(cyc, n);
`endif
        if (sr_req != n[12])   bad($sformatf("sr_req is %b", sr_req));
        if (pw_valid != n[13]) bad($sformatf("pw_valid is %b", pw_valid));
        if (h_rvalid != n[14]) bad($sformatf("h_rvalid is %b", h_rvalid));
        if (n[8] && !h_ready)  bad("DMA request, but the buffer is not ready");
        if (n[11] && !par_valid) bad("no parameter word on in_a");
        if (n[13]) begin
          words++;
          if (pw_data != n[8*22 +: 64]) bad($sformatf("pw_data is %h, expected %h", pw_data, n[8*22 +: 64]));
        end
        if (n[14] && h_rdata != n[8*30 +: 64]) bad($sformatf("h_rdata is %h, expected %h", h_rdata, n[8*30 +: 64]));
      end
      r     = n;
      rst_n = n[0];
      if (!n[0]) known = 1'b1;
      cyc++;
    end
`ifdef CTRL
    err += u_ctrl.err;
`endif
    sva = u_pp.u_sva.err + u_buf.u_bank_sva.err + u_buf.u_rst_sva.err + u_array.u_gap_sva.err;
    $display("%s: %0d cycles, %0d result words compared, %0d errors, %0d assertions failed",
             err + sva == 0 && words > 0 ? "PASS" : "FAIL", cyc, words, err, sva);
    $finish;
  end
endmodule
