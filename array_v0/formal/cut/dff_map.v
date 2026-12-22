// Turn the sky130 D flip-flops of a gate netlist into plain Yosys $_DFF_P_
// cells whose Q drives the netlist net directly (no liberty-internal IQ net),
// so that the flip-flop output keeps the netlist's register name.
(* techmap_celltype = "sky130_fd_sc_hd__dfxtp_1 sky130_fd_sc_hd__dfxtp_2 sky130_fd_sc_hd__dfxtp_4" *)
module _dfxtp_ (input CLK, input D, output Q);
  $_DFF_P_ _TECHMAP_REPLACE_ (.C(CLK), .D(D), .Q(Q));
endmodule

// sky130 flip-flop with enable: next state = DE ? D : Q (liberty next_state
// "(D&DE) | (IQ&!DE)")
(* techmap_celltype = "sky130_fd_sc_hd__edfxtp_1" *)
module _edfxtp_ (input CLK, input D, input DE, output Q);
  wire n;
  $_MUX_ _mux_ (.A(Q), .B(D), .S(DE), .Y(n));
  $_DFF_P_ _TECHMAP_REPLACE_ (.C(CLK), .D(n), .Q(Q));
endmodule
