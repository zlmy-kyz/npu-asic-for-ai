"""Black-box stub of the SRAM macro, taken from the PDK's own Verilog (port list and
directions only), for Verilator and slang. usage: make_sram_stub.py <out.v>  (container)
The PDK model itself cannot be used there: it instantiates a behavioural module."""
import hashlib, re, sys
M = "RM_IHPSG13_1P_1024x64_c2_bm_bist"
P = f"/foss/pdks/ihp-sg13g2/libs.ref/sg13g2_sram/verilog/{M}.v"
t = open(P).read()
head = re.search(rf"^module {M} \(.*?\);", t, re.M | re.S).group(0)
ports = [p.strip() for p in head[head.index("(") + 1:-2].split(",")]
decl = re.findall(r"^\s*((?:input|output)\s*(?:\[\d+:\d+\])?\s*(\w+)\s*;)", t, re.M)
assert sorted(ports) == sorted(n for _, n in decl), "port list and declarations differ"
open(sys.argv[1], "w").write(f"// port list of {M}, from the PDK model\n// sha256 {hashlib.sha256(t.encode()).hexdigest()}; made by npu_v0/scripts/make_sram_stub.py\n"
    f"(* blackbox *)\n{head}\n" + "".join(f"  {d}\n" for d, _ in decl) + "endmodule\n")
