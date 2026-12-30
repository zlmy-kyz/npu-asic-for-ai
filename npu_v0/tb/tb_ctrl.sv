// tb_ctrl.sv : plays the records of sys_trace.py on the controller alone. In the
// middle of cycle n all outputs of cycle n are compared, then the inputs of cycle n
// are driven. Run with +vec=FILE; the last line says PASS or FAIL.
module tb_ctrl #(
  parameter int WB = 2
);
  logic clk = 1'b0;
  always #5 clk = !clk;

  logic [639:0] r = '0;
  logic         rst_n = 1'b1;
  ctrl_dut #(.WB(WB)) dut (
    .clk, .rst_n, .r, .par_valid(r[8*58+6]), .in_a(r[8*62 +: 64]), .sr_req(r[12]), .pw_valid(r[13]),
    .ar_valid(), .ar_pad(), .it_valid(), .it_par(), .it_first(), .it_last(), .pr_valid(), .par_we(),
    .ar_addr(), .pr_addr(), .pw_addr(), .pad_val(), .it_al(), .it_addr(), .cfg());

  string file;
  int    fd, cyc = 0;
  logic  known = 1'b0;                      // after the first reset cycle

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
      if (known && (n[0] || was_reset)) dut.check(cyc, n);   // the outputs before a reset belong to nobody
      r     = n;
      rst_n = n[0];
      if (!n[0]) known = 1'b1;
      cyc++;
    end
    $display("%s: %0d cycles, %0d requests compared, %0d errors",
             dut.err == 0 && dut.requests > 0 ? "PASS" : "FAIL", cyc, dut.requests, dut.err);
    $finish;
  end
endmodule
