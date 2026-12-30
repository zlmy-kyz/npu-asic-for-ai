// ctrl_dut.sv : the controller with a check of all its outputs against a record of
// sys_trace.py. Used by tb_ctrl.sv (inputs from the records) and tb_sys.sv (inputs
// from the real modules). r: record of this cycle, byte i is r[8*i +: 8].
module ctrl_dut #(
  parameter int WB = 2
)(
  input  logic         clk, rst_n,
  input  logic [639:0] r,
  input  logic         par_valid, sr_req, pw_valid,
  input  logic [63:0]  in_a,
  output logic         ar_valid, ar_pad, it_valid, it_par, it_first, it_last, pr_valid, par_we,
  output logic [11:0]  ar_addr, pr_addr, pw_addr,
  output logic [7:0]   pad_val,
  output logic [2:0]   it_al,
  output logic [9+$clog2(WB):0] it_addr,
  output logic [159:0] cfg
);
  logic wt_free, img_free, net_done, stopped;
  npu_ctrl #(.WB(WB)) u_ctrl (
    .clk, .rst_n,
    .run(r[8*59]), .resident(r[8*59+1]), .wt_all(r[8*59+2]), .stop_en(r[8*59+3]), .resume(r[8*59+4]),
    .stop_layer(r[8*60 +: 7]), .stopped, .wt_loaded(r[8*58]), .img_loaded(r[8*58+1]), .wt_free, .img_free, .net_done,
    .ar_valid, .ar_pad, .ar_addr, .pad_val, .it_valid, .it_par, .it_addr, .it_al, .it_first, .it_last,
    .pr_valid, .pr_addr, .pw_addr, .par_valid, .in_a, .par_we, .sr_req, .pw_valid,
    .cfg_ch_step(cfg[11:0]), .cfg_pool(cfg[16]), .cfg_add(cfg[17]), .cfg_old_big(cfg[18]),
    .cfg_zp_out(cfg[31:24]), .cfg_lo(cfg[39:32]), .cfg_hi(cfg[47:40]), .cfg_zp_old(cfg[55:48]),
    .cfg_zp_sum(cfg[63:56]), .cfg_sum_lo(cfg[71:64]), .cfg_sum_hi(cfg[79:72]),
    .cfg_m_in(cfg[110:80]), .cfg_m_sum(cfg[142:112]), .cfg_s_in(cfg[148:144]), .cfg_s_sum(cfg[156:152]));
  assign {cfg[15:12], cfg[23:19], cfg[111], cfg[143], cfg[151:149], cfg[159:157]} = '0;

  int err = 0, requests = 0, last_cyc = 0;

  function automatic void cmp(string what, logic [159:0] got, logic [159:0] want);
    if (got != want) begin
      err++;
      if (err <= 3) $display("cycle %0d: %s is %0h, expected %0h", last_cyc, what, got, want);
    end
  endfunction

  // called in the middle of cycle cyc with the record of that cycle
  function automatic void check(int cyc, logic [639:0] n);
    last_cyc = cyc;
    cmp("ar_valid", 160'(ar_valid), 160'(n[1]));
    cmp("it_valid", 160'(it_valid), 160'(n[3]));
    cmp("pr_valid", 160'(pr_valid), 160'(n[7]));
    cmp("par_we",   160'(par_we),   160'(n[11]));
    cmp("wt_free",  160'(wt_free),  160'(n[8*58+2]));
    cmp("img_free", 160'(img_free), 160'(n[8*58+3]));
    cmp("net_done", 160'(net_done), 160'(n[8*58+4]));
    cmp("stopped",  160'(stopped),  160'(n[8*59+5]));
    requests += int'(n[1]) + int'(n[3]) + int'(n[7]);
    if (n[1]) begin
      cmp("ar_pad", 160'(ar_pad), 160'(n[2]));
      if (!n[2]) cmp("ar_addr", 160'(ar_addr), 160'(n[8*2 +: 12]));
      cmp("pad_val", 160'(pad_val), 160'(n[8*4 +: 8]));
    end
    if (n[3]) begin
      cmp("it_par", 160'(it_par), 160'(n[4]));
      cmp("it_addr", 160'(it_addr), 160'(n[8*6 +: 16]));
      if (!n[4]) cmp("{it_first, it_last, it_al}", 160'({it_first, it_last, it_al}), 160'({n[5], n[6], n[8*5 +: 3]}));
    end
    if (n[7])      cmp("pr_addr", 160'(pr_addr), 160'(n[8*8 +: 12]));
    if (n[13])     cmp("pw_addr", 160'(pw_addr), 160'(n[8*10 +: 12]));
    if (n[8*58+5]) cmp("cfg", cfg, n[8*38 +: 160]);
  endfunction
endmodule
