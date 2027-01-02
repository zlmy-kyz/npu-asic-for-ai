// cdc_sync.sv (soc_v1 spec v0.4) : synchroniser, brings signals of another clock to clk.
// Only for a single line, or for a bus that changes one bit at a time (gray code): every bit may
// arrive one cycle later than its neighbour. d must come straight from a register.
// STAGES stays 3 everywhere (spec, tb/cdc/check_stages.py). Simulation uses tb/cdc/cdc_sync_rand.sv too,
// the same module with a random extra cycle.
module cdc_sync #(
  parameter int W      = 1,
  parameter int STAGES = 3
)(
  input  logic         clk,
  input  logic         rst_n,               // of clk: asynchronous on, synchronous off
  input  logic [W-1:0] d,
  output logic [W-1:0] q
);
  (* ASYNC_REG = "TRUE" *) logic [STAGES-1:0][W-1:0] s;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) s <= '0;
    else        s <= {s[STAGES-2:0], d};
  assign q = s[STAGES-1];
endmodule
