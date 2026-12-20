// pe_os.sv, variant WITHOUT acc reset (array spec v0.1, step 8 comparison).
// Use it in place of rtl/pe_os.sv; the other files are the ones in rtl/.
// PE v1 (2-stage INT8 MAC, acc not reset)
// plus what the output-stationary array needs:
//   - last, forwarded to the right together with a / en / clr
//   - shadow register sh: loaded from acc when a block is finished
//   - shift path sh_in -> sh -> sh_out, used to read the results out downwards
// The multiply / accumulate part is the one of v1/rtl_var/noreset/pe.sv.
// acc is internal here: the array only reads results through sh.
module pe_os #(
  parameter int DW = 8,
  parameter int AW = 32
)(
  input  logic                 clk,
  input  logic                 rst_n,
  input  logic signed [DW-1:0] a_in,
  input  logic signed [DW-1:0] b_in,
  input  logic                 en_in,
  input  logic                 clr_in,
  input  logic                 last_in,
  output logic signed [DW-1:0] a_out,
  output logic signed [DW-1:0] b_out,
  output logic                 en_out,
  output logic                 clr_out,
  output logic                 last_out,
  input  logic                 drain,
  input  logic signed [AW-1:0] sh_in,
  output logic signed [AW-1:0] sh_out
);

  // ---- PE v1 ----
  logic signed [2*DW-1:0] prod_q;    // stage-1 product register (16 bit)
  logic signed [AW-1:0]   prod_ext;  // explicit sign extension to AW bits
  logic signed [AW-1:0]   acc;
  assign prod_ext = {{(AW-2*DW){prod_q[2*DW-1]}}, prod_q};

  always_ff @(posedge clk) begin
    a_out  <= a_in;
    b_out  <= b_in;
    prod_q <= a_in * b_in;
    if (!rst_n) begin
      en_out  <= 1'b0;
      clr_out <= 1'b0;
    end else begin
      en_out  <= en_in;
      clr_out <= clr_in;
    end
    if (en_out) acc <= clr_out ? prod_ext : acc + prod_ext;  // stage 2
  end

  // ---- array extension ----
  logic                 last_q;  // acc received its final value on the last edge
  logic signed [AW-1:0] sh;      // shadow register, not reset
  assign sh_out = sh;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      last_out <= 1'b0;
      last_q   <= 1'b0;
    end else begin
      last_out <= last_in;
      last_q   <= en_out & last_out;
    end
    if (last_q)     sh <= acc;    // load: from the acc register, not the adder
    else if (drain) sh <= sh_in;  // read out: move down one row
  end

endmodule
