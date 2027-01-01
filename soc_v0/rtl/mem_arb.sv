// mem_arb.sv (soc_v0 spec v0.4) : two masters take turns on the memory channel of the CPU
// core (nice_mem_*): a = the NPU, c = the Sobel coprocessor. Nothing is registered on the
// way, a master that has the channel uses it as if it were alone.
//   - The channel gives answers only to reads, in order and without a name. So it changes
//     hands only when every read has been answered.
//   - It changes hands as soon as the owner asks for nothing, or after TURN requests if the
//     other one is waiting. Without that limit a Sobel run would block the NPU to its end.
//   - Writes may still be on their way in the core then. That is fine: the core does all
//     requests in order, whoever made them.
// A request may be withdrawn before it is taken; the core does not look at it before.
module mem_arb #(
  parameter int TURN = 32
)(
  input  logic        clk,
  input  logic        rst,                  // synchronous, active high, like the rest of the SoC
  // NPU
  input  logic        a_req_valid,
  output logic        a_req_ready,
  input  logic [31:0] a_req_addr,
  input  logic        a_req_read,
  input  logic [31:0] a_req_wdata,
  input  logic [3:0]  a_req_wmask,
  output logic        a_rsp_valid,
  input  logic        a_rsp_ready,
  output logic [31:0] a_rsp_rdata,
  // Sobel
  input  logic        c_req_valid,
  output logic        c_req_ready,
  input  logic [31:0] c_req_addr,
  input  logic        c_req_read,
  input  logic [31:0] c_req_wdata,
  input  logic [3:0]  c_req_wmask,
  output logic        c_rsp_valid,
  input  logic        c_rsp_ready,
  output logic [31:0] c_rsp_rdata,
  // core
  output logic        nice_mem_req_valid,
  input  logic        nice_mem_req_ready,
  output logic [31:0] nice_mem_req_addr,
  output logic        nice_mem_req_read,
  output logic [31:0] nice_mem_req_wdata,
  output logic [3:0]  nice_mem_req_wmask,
  input  logic        nice_mem_rsp_valid,
  output logic        nice_mem_rsp_ready,
  input  logic [31:0] nice_mem_rsp_rdata
);
  localparam int TW = $clog2(TURN + 1);

  logic          own;                       // 1: a has the channel
  logic [TW-1:0] turn;                      // requests of the owner in this turn, stays at TURN
  logic [2:0]    fly;                       // reads not answered yet; the core holds at most 5
  logic          own_valid, other_valid, stop, go, got;
  assign own_valid   = own ? a_req_valid : c_req_valid;
  assign other_valid = own ? c_req_valid : a_req_valid;
  assign stop        = other_valid && turn == TW'(TURN);
  assign go          = nice_mem_req_valid && nice_mem_req_ready;
  assign got         = nice_mem_rsp_valid && nice_mem_rsp_ready;

  always_ff @(posedge clk)
    if (rst) begin
      own  <= 1'b0;
      turn <= '0;
      fly  <= '0;
    end else begin
      fly <= fly + {2'd0, go && nice_mem_req_read} - {2'd0, got};
      if (other_valid && !nice_mem_req_valid && fly == '0) begin
        own  <= !own;
        turn <= '0;
      end else if (go && turn != TW'(TURN)) turn <= turn + 1'b1;
    end

  assign nice_mem_req_valid = own_valid && !stop;
  assign nice_mem_req_addr  = own ? a_req_addr  : c_req_addr;
  assign nice_mem_req_read  = own ? a_req_read  : c_req_read;
  assign nice_mem_req_wdata = own ? a_req_wdata : c_req_wdata;
  assign nice_mem_req_wmask = own ? a_req_wmask : c_req_wmask;
  assign nice_mem_rsp_ready = own ? a_rsp_ready : c_rsp_ready;
  assign a_req_ready = own  && !stop && nice_mem_req_ready;
  assign c_req_ready = !own && !stop && nice_mem_req_ready;
  assign a_rsp_valid = own  && nice_mem_rsp_valid;
  assign c_rsp_valid = !own && nice_mem_rsp_valid;
  assign a_rsp_rdata = nice_mem_rsp_rdata;
  assign c_rsp_rdata = nice_mem_rsp_rdata;

endmodule
