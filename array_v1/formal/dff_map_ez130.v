// Turn the EZ130 D flip-flops of a gate netlist into plain Yosys $_DFF_P_
// cells whose Q drives the netlist net directly (no liberty-internal IQ net),
// so that the flip-flop output keeps the netlist's register name.
// Only DFFQ (no reset, no scan) is mapped: any other flip-flop type in the
// netlist is left as it is and cut_pair.py stops on it.
(* techmap_celltype = "DFFQX1 DFFQX1P5 DFFQX2 DFFQX3 DFFQX4 DFFQX6" *)
module _dffq_ (input CK, input D, output Q);
  $_DFF_P_ _TECHMAP_REPLACE_ (.C(CK), .D(D), .Q(Q));
endmodule
