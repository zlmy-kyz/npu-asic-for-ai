// drain_ctrl.sv : read-out control of the array.
// With in_last on the port in cycle L, last_i (behind the interface register)
// is high in cycle L+1. The 2N-stage delay line puts start in cycle L+2N+1,
// and the output registers add the last cycle:
//   out_valid  cycles L+2N+2 .. L+3N+1   (N cycles, rows N-1 .. 0)
//   drain      cycles L+2N+2 .. L+3N     (N-1 cycles)
// Blocks are at least 3N-2 cycles apart, so a start never meets a running
// read-out. Everything is reset: a reset drops a pending read-out.
module drain_ctrl #(
  parameter int N = 8              // N >= 2
)(
  input  logic                 clk,
  input  logic                 rst_n,
  input  logic                 last_i,
  output logic                 drain,
  output logic                 out_valid,
  output logic [$clog2(N)-1:0] out_row
);
  localparam int RW = $clog2(N);

  logic [2*N-1:0] dly;
  logic           start;
  assign start = dly[2*N-1];

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      dly       <= '0;
      drain     <= 1'b0;
      out_valid <= 1'b0;
      out_row   <= '0;
    end else begin
      dly <= {dly[2*N-2:0], last_i};
      if (start) begin
        drain     <= 1'b1;
        out_valid <= 1'b1;
        out_row   <= RW'(N - 1);
      end else if (out_row != '0) begin  // rows N-1 .. 1 are followed by one more
        drain     <= (out_row != RW'(1));
        out_row   <= out_row - RW'(1);
      end else begin
        out_valid <= 1'b0;
      end
    end
  end

endmodule
