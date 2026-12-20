// Formal check (spec v1): gate netlist pe_wrap vs RTL (renamed gold_pe_wrap).
// -DPIPE2: 2-stage PE (v1). -DACCRST: acc has a sync reset (v1 choice), so
// equality must also hold from the first reset cycle on.
// Property: once a load (en=1, clr=1) has reached the PE, acc of the gate
// netlist equals acc of the RTL forever after, from ANY initial 0/1 state.
module chk(input clk, input rst_n, input [7:0] a_in, input [7:0] b_in,
           input en_in, input clr_in);
  wire [31:0] acc_g, acc_n;
  wire [7:0] ag, an, bg, bn;
  wire eg, en_, cg, cn;
  gold_pe_wrap g(.clk(clk), .rst_n(rst_n), .a_in(a_in), .b_in(b_in), .en_in(en_in), .clr_in(clr_in),
                 .a_out(ag), .b_out(bg), .en_out(eg), .clr_out(cg), .acc(acc_g));
  pe_wrap      n(.clk(clk), .rst_n(rst_n), .a_in(a_in), .b_in(b_in), .en_in(en_in), .clr_in(clr_in),
                 .a_out(an), .b_out(bn), .en_out(en_), .clr_out(cn), .acc(acc_n));
  reg enq = 1'b0, clrq = 1'b0, valid = 1'b0, warm = 1'b0, warm2 = 1'b0;
  reg enq2 = 1'b0, clrq2 = 1'b0, warm3 = 1'b0;
  always @(posedge clk) begin
    warm  <= 1'b1;
    warm2 <= warm;
    enq  <= rst_n & en_in;
    clrq <= rst_n & clr_in;
    enq2  <= rst_n & enq;   // pipe2: en/clr one more cycle inside the PE
    clrq2 <= rst_n & clrq;
    warm3 <= warm2;
`ifdef ACCRST
    if (!rst_n) valid <= 1'b1;   // acc <= 0 in both designs
`endif
`ifdef PIPE2
    if (warm3 & enq2 & clrq2) valid <= 1'b1;
`else
    if (warm & enq & clrq) valid <= 1'b1;
`endif
  end
  always @* if (valid) assert (acc_g == acc_n);
  always @* if (warm2) assert (ag == an && bg == bn && eg == en_ && cg == cn);
endmodule
