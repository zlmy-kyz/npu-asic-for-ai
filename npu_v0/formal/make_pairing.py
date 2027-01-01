#!/usr/bin/env python3
"""pairing.txt of RTL 7d43014: the table of TASK.md (step 4) written out bit by bit, plus the names that differ.  usage: make_pairing.py > pairing.txt"""
R = range
def p(k, *w): print(k, *w)
print("# class, register of the RTL, ...; made by make_pairing.py; the classes are explained in lec.py")
print("# constants: 185")
for n in ["u_dma.m_req_addr", "u_regs.job_img", "u_regs.job_res", "u_regs.dump_dst"]: [p("const", f"{n}[{i}]", 0) for i in R(3)]
[p("const", f"u_regs.wgt_addr[{i}]", 0) for i in R(7)]
for j in R(4):
    u = f"u_pp.g_lane[{j}].u_lane."
    [p("const", f"{u}s2[{i}]", int(i == 159)) for i in (39, 79, 119, 159)]
    [p("const", f"{u}c2[{i}]", 0) for b in (0, 40, 80, 120) for i in R(b, b + 5)]; p("const", u + "c2[159]", 0)
    [p("const", f"{u}c3[{i}]", 0) for i in R(10)]; [p("const", f"{u}c8[{i}]", 0) for i in R(6)]
p("const", "u_pp.rnd4[31]", 0); p("const", "u_pp.rnd_in[31]", 0)
print("# always equal: 5")
p("merge", "u_regs.clearing", "u_regs.halt"); [p("merge", f"u_pp.g_lane[{j}].u_lane.s8[39]", f"u_pp.g_lane[{j}].u_lane.neg8") for j in R(4)]
print("# nobody uses them: 260")
[p("unused", f"u_array.g_row[{r}].g_col[7].u_pe.a_out[{i}]") for r in R(8) for i in R(8)]; [p("unused", f"u_array.g_row[7].g_col[{c}].u_pe.b_out[{i}]") for c in R(8) for i in R(8)]
[p("unused", f"u_buf.win[{8 * b + i}]") for b in (0, 1, 3, 5, 7) for i in R(8)]
for j in R(4):
    u = f"u_pp.g_lane[{j}].u_lane."
    [p("unused", f"{u}s2[{i}]") for i in R(5)]; [p("unused", f"{u}s3[{i}]") for i in (*R(10), 63)]; p("unused", u + "c3[63]"); [p("unused", f"{u}s8[{i}]") for i in R(6)]
print("# recoded, and copies that the synthesis made: 2 bits become 4, 2 more")
p("job", "u_dma.job", "u_dma.job"); 
p("copy", "u_dma._0000_", "u_dma.load_i"); p("copy", "u_dma._0001_", "u_dma.done_i")
print("# same register, another name in the netlist: words of the delay lines, and small7[8]")
for s, w in (("a", 8), ("b", 8), ("ctl", 3)):
    for k in (2, 3, 5):      # r[0] of the netlist holds the whole line
        [p("alias", f"u_array.g_skew[{k}].g_dly.u_{s}.r[{j}][{i}]", f"u_array.g_skew[{k}].g_dly.u_{s}.r[0][{w * j + i}]") for j in R(1, k) for i in R(w)]
    for k in (4, 6, 7):      # the last word goes by the name of the wire behind it
        o = (71 - k if s == "b" else (7 - k) * 9 + 8) * w; [p("alias", f"u_array.g_skew[{k}].g_dly.u_{s}.r[{k - 1}][{i}]", f"u_array.{s}_l[{o + i}]") for i in R(w)]
[p("alias", f"u_pp.g_lane[{j}].u_lane.small7[8]", f"u_pp.g_lane[{j}].u_lane.s8_d[39]") for j in R(4)]
