// pe_array.sv (array spec v0.1) : N x N INT8 output-stationary systolic array,
// C = A * B, with un-skewed inputs and row-by-row read-out.
//   - inputs are registered once, then skewed: row i by i cycles, column j by j
//   - a / en / clr / last move right, b moves down, results stay in the PEs
//   - finished results go to the shadow registers and are shifted out at the
//     bottom, row N-1 first, while the next block is being accumulated
// No back-pressure. Two in_last must be at least 3N-2 cycles apart (checked in
// simulation by tb/pe_array_sva.sv).
//
// The array ports are packed (element i in bits [i*W +: W]), so the RTL and the
// synthesised netlist have the same port shape. Elements are two's complement.
module pe_array #(
  parameter int N  = 8,            // N >= 2
  parameter int DW = 8,
  parameter int AW = 32
)(
  input  logic                 clk,
  input  logic                 rst_n,
  input  logic [N-1:0][DW-1:0] in_a,      // column k of A: in_a[i] = A[i][k]
  input  logic [N-1:0][DW-1:0] in_b,      // row k of B:    in_b[j] = B[k][j]
  input  logic                 in_valid,
  input  logic                 in_first,
  input  logic                 in_last,
  output logic                 out_valid,
  output logic [$clog2(N)-1:0] out_row,
  output logic [N-1:0][AW-1:0] out_c      // row out_row of C: out_c[j]
);

  // ---- interface registers ----
  logic [N-1:0][DW-1:0] a_q, b_q;
  logic                 valid_q, first_q, last_q;

  always_ff @(posedge clk) begin
    a_q <= in_a;
    b_q <= in_b;
    if (!rst_n) begin
      valid_q <= 1'b0;
      first_q <= 1'b0;
      last_q  <= 1'b0;
    end else begin
      valid_q <= in_valid;
      first_q <= in_first;
      last_q  <= in_last;
    end
  end

  // flags only count in a valid cycle
  logic [2:0] ctl;                        // {last, clr, en}
  assign ctl = {last_q & valid_q, first_q & valid_q, valid_q};

  // ---- links between PEs: [row][column], index N is the right / bottom edge ----
  logic [DW-1:0] a_l   [N][N+1];
  logic [2:0]    ctl_l [N][N+1];
  logic [DW-1:0] b_l   [N+1][N];
  logic [AW-1:0] sh_l  [N+1][N];
  logic          drain;

  // ---- input skew ----
  for (genvar i = 0; i < N; i++) begin : g_skew
    if (i == 0) begin : g_none
      assign a_l[0][0]   = a_q[0];
      assign ctl_l[0][0] = ctl;
      assign b_l[0][0]   = b_q[0];
    end else begin : g_dly
      skew_dly     #(.W(DW), .D(i)) u_a   (.clk, .d(a_q[i]), .q(a_l[i][0]));
      skew_dly_rst #(.W(3),  .D(i)) u_ctl (.clk, .rst_n, .d(ctl), .q(ctl_l[i][0]));
      skew_dly     #(.W(DW), .D(i)) u_b   (.clk, .d(b_q[i]), .q(b_l[0][i]));
    end
  end

  // ---- PE grid ----
  for (genvar i = 0; i < N; i++) begin : g_row
    for (genvar j = 0; j < N; j++) begin : g_col
      pe_os #(.DW(DW), .AW(AW)) u_pe (
        .clk,
        .rst_n,
        .a_in    (a_l[i][j]),
        .b_in    (b_l[i][j]),
        .en_in   (ctl_l[i][j][0]),
        .clr_in  (ctl_l[i][j][1]),
        .last_in (ctl_l[i][j][2]),
        .a_out   (a_l[i][j+1]),
        .b_out   (b_l[i+1][j]),
        .en_out  (ctl_l[i][j+1][0]),
        .clr_out (ctl_l[i][j+1][1]),
        .last_out(ctl_l[i][j+1][2]),
        .drain,
        .sh_in   (sh_l[i][j]),
        .sh_out  (sh_l[i+1][j])
      );
    end
  end

  // ---- read-out ----
  drain_ctrl #(.N(N)) u_drain (
    .clk, .rst_n, .last_i(ctl[2]), .drain, .out_valid, .out_row
  );

  // ---- array edges ----
  logic [N-1:0] unused_edge;              // links that leave the array
  for (genvar j = 0; j < N; j++) begin : g_edge
    assign sh_l[0][j]     = '0;           // zeros move in from the top
    assign out_c[j]       = sh_l[N][j];
    assign unused_edge[j] = &{a_l[j][N], ctl_l[j][N], b_l[N][j]};
  end
  wire unused_ok = &{1'b0, unused_edge};

endmodule
