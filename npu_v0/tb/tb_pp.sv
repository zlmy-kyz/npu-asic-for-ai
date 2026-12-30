// tb_pp.sv : plays the records of pp_vectors.py on npu_pp, one record per cycle.
// In the middle of cycle n the outputs of cycle n are compared, then the inputs of
// cycle n are driven. Run with +vec=FILE; the last line says PASS or FAIL.
module tb_pp;
  logic clk = 1'b0;
  always #5 clk = !clk;

  logic [639:0]      r;                     // byte i of the record is r[8*i +: 8]
  logic              rst_n = 1'b1;
  logic              par_we, out_valid, pr_rvalid, sr_req, pw_valid;
  logic [2:0]        out_row;
  logic [63:0]       in_a, pr_rdata;
  logic [255:0]      out_c;
  logic [7:0][7:0]   pw_data;
  logic [159:0]      cfg;

  npu_pp dut (
    .clk, .rst_n, .out_valid, .out_row, .out_c, .par_we, .in_a,
    .cfg_ch_step(cfg[11:0]), .cfg_pool(cfg[16]), .cfg_add(cfg[17]), .cfg_old_big(cfg[18]),
    .cfg_zp_out(cfg[31:24]), .cfg_lo(cfg[39:32]), .cfg_hi(cfg[47:40]), .cfg_zp_old(cfg[55:48]),
    .cfg_zp_sum(cfg[63:56]), .cfg_sum_lo(cfg[71:64]), .cfg_sum_hi(cfg[79:72]),
    .cfg_m_in(cfg[110:80]), .cfg_m_sum(cfg[142:112]), .cfg_s_in(cfg[148:144]), .cfg_s_sum(cfg[156:152]),
    .sr_req, .pr_rvalid, .pr_rdata, .pw_valid, .pw_data);

  string file;
  int    fd, cyc = 0, err = 0, words = 0;

  function automatic void bad(string what);
    err++;
    if (err <= 3) $display("cycle %0d: %s", cyc, what);
  endfunction

  initial begin
    if (!$value$plusargs("vec=%s", file)) $fatal(1, "+vec=FILE is missing");
    fd = $fopen(file, "rb");
    if (fd == 0) $fatal(1, "cannot open %s", file);
    forever begin
      @(negedge clk);
      if ($fread(r, fd) != 80) break;
      if (r[6]) begin
        if (sr_req != r[4])   bad($sformatf("sr_req is %b", sr_req));
        if (pw_valid != r[5]) bad($sformatf("pw_valid is %b", pw_valid));
        if (r[5]) begin
          words++;
          if (pw_data != r[8*50 +: 64]) bad($sformatf("pw_data is %h, expected %h", pw_data, r[8*50 +: 64]));
        end
      end
      {pr_rvalid, out_valid, par_we, rst_n} = r[3:0];
      out_row  = r[10:8];
      in_a     = r[8*2 +: 64];
      out_c    = r[8*10 +: 256];
      pr_rdata = r[8*42 +: 64];
      cfg      = r[8*58 +: 160];
      cyc++;
    end
    err += dut.u_sva.err;
    $display("%s: %0d cycles, %0d result words compared, %0d errors, %0d of them assertions",
             err == 0 && words > 0 ? "PASS" : "FAIL", cyc, words, err, dut.u_sva.err);
    $finish;
  end
endmodule
