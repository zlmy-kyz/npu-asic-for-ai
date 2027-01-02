// cdc_sync_rand.sv : stands in for rtl/cdc_sync.sv in simulation. A bit that changed less than
// cdc_tb::win ps before the edge may still be seen with its old value, every bit on its own: this is
// a metastable register that falls back, or a wire that is longer than its neighbour.
// Only at the first edge after the change: once the new value was seen, it stays.
// win has to be shorter than a period of the sending clock. The layout is held to that by
// set_max_delay and set_bus_skew. So of a gray counter never more than one bit is open.
package cdc_tb;
  int win  = 0;                             // ps, set by the testbench
  int late = 0;                             // how often the old value was taken
endpackage
module cdc_sync #(
  parameter int W      = 1,
  parameter int STAGES = 3
)(
  input  logic         clk,
  input  logic         rst_n,
  input  logic [W-1:0] d,
  output logic [W-1:0] q
);
  logic [STAGES-1:0][W-1:0] s;
  logic [W-1:0]             old, now, take;
  longint                   t [W], edge_at = 0;       // when the bit changed, when the last edge was
  initial begin old = d; now = d; for (int i = 0; i < W; i++) t[i] = -1; end
  always @(d) for (int i = 0; i < W; i++) if (d[i] != now[i]) begin old[i] = now[i]; now[i] = d[i]; t[i] = $time; end
  always @(posedge clk or negedge rst_n)
    if (!rst_n) s <= '0;
    else begin
      take = d;
      for (int i = 0; i < W; i++)
        if (t[i] >= edge_at && $time - t[i] < longint'(cdc_tb::win) && $urandom_range(1) == 1) begin take[i] = old[i]; cdc_tb::late++; end
      edge_at = $time;
      s <= {s[STAGES-2:0], take};
    end
  assign q = s[STAGES-1];
endmodule
