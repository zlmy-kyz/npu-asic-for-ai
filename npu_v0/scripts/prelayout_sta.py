"""Pre-layout STA of npu_pp or npu_top, broken down by path class. Adapted from
array_v1/scripts/prelayout_sta.py: same buffering, constraints and derating.

  raw       the netlist as Yosys wrote it, ideal clock, no wires
  buffered  the same netlist after OpenROAD repair_design without placement (all
            wire lengths zero) and buffer_ports, buffered once in the slow corner

An estimate, not sign-off: there are no wires and no clock tree. Nets with a very
large fanout (core_rst_n, m1, e4, the layer settings) are not buffered into a real
tree without a placement, so classes that start at them are marked "fanout" and are
kept apart from the classes named in TASK.md.

A class is (start registers, end registers); start and end are regular expressions on
the register name (hierarchical name without the bit), "SRAM" is the macro. The worst
path of each class is written out in full.

usage (container): prelayout_sta.py <run> <out dir>
writes <out>/prelayout_sta.json, <out>/<class>.rpt, <out>/buffered.nl.v
"""
import glob, json, os, re, subprocess, sys
from netlist_nv0 import Netlist, PDK, SRAM

HERE = os.path.dirname(os.path.abspath(__file__))
SS, L = "nom_ss_1p08v_125c", r"g_lane\[\d+\]\.u_lane\."
CORNERS = {"nom_ss_1p08v_125c": ("ss_1p08v_125c", "slow_1p08V_125C"), "nom_tt_1p20v_25c": ("tt_1p20v_25c", "typ_1p20V_25C"),
           "nom_ff_1p32v_m40c": ("ff_1p32v_m40c", "fast_1p32V_m55C")}
CFG = r"u_ctrl\.(?:u_cfg\.)?(?:cfg_\w+|\w+)"
# name, start, end, kind (task = asked for in TASK.md, more = for completeness, fanout = starts at a high-fanout net)
PP = [
    ("pp_mul_x1", L + r"x1", L + r"p_(lo|hi)2", "task"),
    ("pp_mul_m1", r"(g_lane\[\d+\]\.u_lane\.)?m1", L + r"p_(lo|hi)2", "fanout"),
    ("pp_round2_hi4", L + r"hi4", L + r"y5", "task"),
    ("pp_round2_e4", r"e4", L + r"y5", "fanout"),
    ("pp_short_small7", L + r"small7", L + r"sp8", "task"),
    ("pp_short_r9", L + r"r9", L + r"b10", "task"),
    ("pp_mul_add", L + r"p_(lo|hi)2", L + r"p3", "more"),
    ("pp_round1", L + r"p3", L + r"hi4", "more"),
    ("pp_clamp", L + r"y5", L + r"(q|pw_data)", "more"),
    ("pp_bias_to_x1", r"(g_lane\[\d+\]\.u_lane\.)?bias1?", L + r"x1", "more"),
    # 4 lanes only: rows wait in a queue, the bias is chosen one cycle early
    ("pp_queue_to_x1", r"queue(\[\d+\])*", L + r"x1", "task4"),
    ("pp_half_qv_to_x1", r"(half|qv)", L + r"x1", "fanout4"),
    ("pp_row_to_bias1", r"(row|half|qv)", r"(g_lane\[\d+\]\.u_lane\.)?bias1", "task4"),
    ("pp_pop_to_queue", r"(half|qv)", r"queue(\[\d+\])*", "fanout4"),
    ("pp_wait_to_7", r"(" + L + r"(q_wait(\[\d+\])*|old)|old_lo)", L + r"(big7|small7)", "more4"),
    ("pp_row_to_x1", r"(g_lane\[\d+\]\.u_lane\.)?(pool_go|go_pool|go_sum)", L + r"x1", "fanout"),
    ("pp_sum_to_x1", L + r"(b10|big10)", L + r"x1", "more"),
]
# RTL 7d43014 (spec v0.11): no stage has more than one long carry chain; classes of TASK.md "step 2, second try".
# Registers outside the lanes can carry the name of a port of lane 0, so the lane prefix is optional (O).
O = r"(?:g_lane\[\d+\]\.)?(?:u_lane\.)?"
PP11 = [
    ("pp_sel", r".*", L + r"[ab]0", "task"),
    ("pp_sel_queue", O + r"queue(\[\d+\])*", L + r"[ab]0", "more"),
    ("pp_sel_half", O + r"(half_l|wait_l|half|qv)", L + r"[ab]0", "fanout"),
    ("pp_sel_other", O + r"(bias1?|b10|big10|pool_\w+|go_\w+)", L + r"[ab]0", "more"),
    ("pp_add_bias", L + r"[ab]0", L + r"x1", "task"),
    ("pp_mul1_x1", L + r"x1", L + r"[sc]2", "task"),
    ("pp_mul1_m1", L + r"m1", L + r"[sc]2", "task"),
    ("pp_mul2", L + r"[sc]2", L + r"[sc]3", "task"),
    ("pp_mul3_round", L + r"[sc]3", L + r"hi4", "task"),
    ("pp_round2_hi4", L + r"hi4", L + r"y5", "task"),
    ("pp_round2_e4", O + r"(e4|rnd4)", L + r"y5", "task"),
    ("pp_clamp", O + r"(y5|zp5|lo5|hi5|lo5_z|hi5_z)", L + r"(q|pw_data)", "task"),
    ("pp_short_small7", O + r"(small7|m_in|neg8|s8_d)", L + r"([sc]8|neg8)", "task"),
    ("pp_short_add", O + r"([sc]8|neg8)", L + r"r9", "task"),
    ("pp_short_r9", O + r"(r9|s_in|rnd_in)", L + r"b10", "task"),
    ("pp_param", O + r"(mult|shift|row1|row4|two)(\[\d+\])*", O + r"(m1|e4|rnd4)", "task"),
    ("pp_wait_to_7", O + r"(q_wait(\[\d+\])*|old|old_lo)", L + r"(big7|small7|s8_d)", "more"),
    ("pp_row_to_bias1", O + r"(row|half|qv)", O + r"bias1", "more"),
    ("pp_pop_to_queue", O + r"(half|qv)", O + r"queue(\[\d+\])*", "fanout"),
    ("pp_pool", O + r"(pool_\w+)", O + r"(pool_\w+)", "more"),
]
U = lambda c: [(n, r"u_pp\." + s, r"u_pp\." + e, k) for n, s, e, k in c]
top = lambda pp, x1: [
    ("sram_out", "SRAM", r"u_buf\.(a_q|w_q)", "task"),
    ("sram_out_any", "SRAM", r".*", "more"),
    ("sram_in", r"(?!u_regs\.core_rst).*", "SRAM", "task"),
    *U(pp),
    ("ctrl", r"u_ctrl\..*", r"u_ctrl\..*", "task"),
    ("array", r"u_array\..*", r"u_array\..*", "task"),
    ("array_mult", r"u_array\..*", r"u_array\..*\.u_pe\.prod\w*", "task"),
    ("array_acc", r"u_array\..*", r"u_array\..*\.u_pe\.acc", "task"),
    ("buf", r"u_buf\..*", r"u_buf\..*", "more"),
    ("dma", r"u_dma\..*", r"u_dma\..*", "more"),
    ("regs", r"u_regs\..*", r"u_regs\..*", "more"),
    ("array_out_c_to_x1", r"u_array\..*(out_c|sh_out)", r"u_pp\." + L + x1, "task"),
    ("array_out_c_to_pp", r"u_array\..*(out_c|sh_out)", r"u_pp\..*", "more"),
    ("array_row_to_pp", r"u_array\..*(out_row|out_valid)", r"u_pp\..*", "fanout"),
    ("pp_to_ctrl", r"u_pp\..*", r"u_ctrl\..*", "more"),
    ("ctrl_to_pp", r"u_ctrl\..*", r"u_pp\..*", "fanout"),
    ("buf_to_pp", r"u_buf\..*", r"u_pp\..*", "more"),
    ("pp_any", r".*", r"u_pp\..*", "more"),           # everything that ends in the post-processing or in the controller:
    ("ctrl_any", r".*", r"u_ctrl\..*", "more"),       # nothing may be missed by the classes above
    ("core_rst_n", r"u_regs\.core_rst_n", r".*", "fanout"),
    # asked for in the step 2 trial
    ("core_rst_to_sram", r"u_regs\.core_rst_n", "SRAM", "fanout"),
    ("array_drain", r"u_array\.u_drain\.drain", r".*", "fanout"),
]

# repair_design works by the position of the loads and nothing is placed, so now and then it leaves
# a net as it is (core_rst_n of the 4-lane netlist, 565 loads; in the 8-lane netlist it built a tree).
# Nets that still have more than 200 loads get a plain tree here, 10 loads to a buffer. Every such net
# is reported (TREE lines), and the number of connected inputs must be the same before and after.
TREE = """
set block [ord::get_db_block]
proc connected {} { set n 0; foreach i [[ord::get_db_block] getInsts] { foreach t [$i getITerms] { if {[$t isInputSignal] && [$t getNet] ne "NULL"} { incr n } } }; return $n }
set tree_n 0; set tree_before [connected]
foreach net [$block getNets] {
  if {[$net getSigType] ne "SIGNAL" || [$net getName] eq "clk"} { continue }
  set loads {}
  foreach t [$net getITerms] { if {[$t isInputSignal]} { lappend loads $t } }
  if {[llength $loads] <= 200} { continue }
  puts "TREE [$net getName] [llength $loads]"
  foreach cell {BUFX3 BUFX6} {
    if {[llength $loads] <= 10} { break }
    set next {}
    for {set i 0} {$i < [llength $loads]} {incr i 10} {
      set b [odb::dbInst_create $block [[ord::get_db] findMaster $cell] tree_buf_$tree_n]
      set w [odb::dbNet_create $block tree_net_$tree_n]; incr tree_n
      foreach t [lrange $loads $i [expr $i + 9]] { $t disconnect; $t connect $w }
      [$b findITerm Y] connect $w; [$b findITerm A] connect $net
      lappend next [$b findITerm A]
    }
    set loads $next
  }
}
if {[connected] != $tree_before + $tree_n} { puts "TREE lost connections: $tree_before + $tree_n, now [connected]"; exit 1 }""".strip()


def main():
    run, out = sys.argv[1:3]; os.makedirs(out, exist_ok=True); out = os.path.abspath(out)
    N = Netlist(run)
    sdc = glob.glob(f"{run}/*-openroad-staprepnr/{SS}/resolved.sdc") or glob.glob(f"{run}/*-openroad-staprepnr/*_ss_1p08v_125c/resolved.sdc")
    sdc = os.path.abspath(sdc[0])
    regs = {c: N.reg(c) for c in N.cells if N.is_ff(c)}; mems = [c for c in N.cells if N.is_mem(c)]
    v11 = any(re.search(r"u_lane\.a0$", n) for n, _ in regs.values())
    pp, x1 = (PP11, r"[ab]0") if v11 else (PP, r"x1")
    classes = top(pp, x1) if N.top == "npu_top" else pp
    esc = lambda n: n.replace("[", "\\[").replace("]", "\\]")
    pin = {}
    def pins(rx, side):
        if rx == "SRAM": return [f"{esc(m)}/A_CLK" for m in mems] if side == "s" else ["@SRAM_IN"]
        return [f"{esc(c)}/{'CK' if side == 's' else 'D'}" for c, (n, b) in regs.items() if re.fullmatch(rx, n)]
    # classes of the 4-lane version ("...4") exist only if the netlist has a queue
    four = any(re.search(r"(^|\.)queue(\[|$)", n) for n, _ in regs.values())
    classes = [(n, s, e, k.rstrip("4")) for n, s, e, k in classes if four or not k.endswith("4")]
    names = os.path.join(out, "classes.tcl"); size = {}
    with open(names, "w") as f:
        f.write("set memin {}\n")
        for m in mems:
            f.write(f"foreach p [get_pins {{{esc(m)}/*}}] {{ if {{[get_property $p direction] eq \"input\" && ![string match */A_CLK [get_full_name $p]] && ![string match */A_DLY [get_full_name $p]] && ![string match */A_BIST* [get_full_name $p]]}} {{ lappend memin $p }} }}\n")
        for n, s, e, k in classes:
            sp, ep = pins(s, "s"), pins(e, "e"); size[n] = [len(sp), len(ep) if ep != ["@SRAM_IN"] else "sram inputs"]
            assert sp and ep, f"class {n} is empty: {size[n]}"
            f.write(f"set cs({n}) {{{' '.join(sp)}}}\n" + (f"set ce({n}) $memin\n" if ep == ["@SRAM_IN"] else f"set ce({n}) {{{' '.join(ep)}}}\n"))

    def tcl(corner, netlist, tag, repair):
        lib, mlib = CORNERS[corner]
        t = [f"read_lef {PDK}/ez130_8t/lef/ez130_sg13g2_tech.lef", f"read_lef {PDK}/ez130_8t/lef/ez130_8t.lef"]
        if mems: t += [f"read_lef {PDK}/sg13g2_sram/lef/{SRAM}.lef", f"read_liberty {PDK}/sg13g2_sram/lib/{SRAM}_{mlib}.lib.gz"]
        t += [f"read_liberty {PDK}/ez130_8t/lib/ez130_8t_{lib}.lib.gz", f"read_verilog {netlist}", f"link_design {N.top}", f"read_sdc {sdc}",
              "set_max_fanout 10 [current_design]", "set_max_transition 1.0 [current_design]", f"source {names}"]
        if repair:
            ban = [l.split("#")[0].strip() for l in open(f"{HERE}/../flow/ez130_exclude.cells")]
            t += [f"set_dont_use [get_lib_cells */{c}]" for c in ban if c]
            t += ["initialize_floorplan -utilization 60 -aspect_ratio 1 -core_space 5 -site CoreSite", "buffer_ports -inputs -outputs",
                  "repair_design", TREE, "puts \"AREA [rsz::design_area]\"", f"write_verilog {out}/buffered.nl.v"]
        t += [f"puts \"WS {tag} {corner} [worst_slack -max]\"",
              "proc one {tag corner name p} { if {[llength $p] == 0} { puts \"CAT $tag $corner $name none\"; return }; set p [lindex $p 0]; puts \"CAT $tag $corner $name [get_property $p slack] [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]\" }"]
        for n, s, e, k in classes:
            t += [f"one {tag} {corner} {n} [find_timing_paths -path_delay max -from $cs({n}) -to $ce({n}) -group_path_count 1]"]
            if tag == "buffered" and corner == SS:
                t += [f"report_checks -path_delay max -from $cs({n}) -to $ce({n}) -format full_clock_expanded -fields {{fanout cap slew}} -digits 3 > {out}/{n}.rpt"]
        t += [f"one {tag} {corner} reg2reg [find_timing_paths -path_delay max -from [all_registers -clock_pins] -to [all_registers -data_pins] -group_path_count 1]",
              f"one {tag} {corner} from_input [find_timing_paths -path_delay max -from [all_inputs] -group_path_count 1]",
              f"one {tag} {corner} to_output [find_timing_paths -path_delay max -to [all_outputs] -group_path_count 1]"]
        if tag == "buffered" and corner == SS:
            # worst path of every endpoint, for the table start block -> end block
            t += ["foreach p [find_timing_paths -path_delay max -from [all_registers -clock_pins] -to [all_registers -data_pins] -group_path_count 100000] { puts \"END [get_property $p slack] [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]\" }",
                  "report_checks -unconstrained -format end > /dev/null", "check_setup -verbose"]
        t += [f"puts \"DRV {tag} {corner} slew [sta::max_slew_violation_count] cap [sta::max_capacitance_violation_count]\"", "exit"]
        f = f"{out}/{tag}.{corner}"; open(f + ".tcl", "w").write("\n".join(t) + "\n")
        return subprocess.Popen(["/foss/tools/openroad-librelane/bin/openroad", "-exit", "-no_init", f + ".tcl"], stdout=open(f + ".log", "w"), stderr=subprocess.STDOUT), f + ".log"

    raw = tcl(SS, N.verilog, "raw", False); buf = tcl(SS, N.verilog, "buffered", True)
    rc = {"raw": raw[0].wait(), "buffered": buf[0].wait()}; logs = [raw[1], buf[1]]
    rest = [tcl(c, f"{out}/buffered.nl.v", "buffered", False) for c in CORNERS if c != SS]
    for p, lg in rest: rc[os.path.basename(lg)] = p.wait(); logs.append(lg)
    def nm(p):
        if "/" not in p: return p
        c, q = p.rsplit("/", 1); c = c.replace("\\", "")
        return f"{regs[c][0]}[{regs[c][1]}]" if c in regs else f"{c}/{q}"
    res = {"rc": rc, "sdc": sdc, "class_sizes": size, "kinds": {n: k for n, _, _, k in classes}, "ws": {}, "cat": {}, "drv": {}, "ends": []}
    for lg in logs:
        for line in open(lg):
            w = line.split()
            if not w: continue
            if w[0] == "WS": res["ws"].setdefault(w[1], {})[w[2]] = float(w[3])
            elif w[0] == "CAT": res["cat"].setdefault(w[1], {}).setdefault(w[2], {})[w[3]] = None if w[4] == "none" else {"slack": float(w[4]), "start": nm(w[5]), "end": nm(w[6])}
            elif w[0] == "DRV": res["drv"].setdefault(w[1], {})[w[2]] = {w[i]: int(w[i + 1]) for i in (3, 5)}
            elif w[0] == "TREE": res.setdefault("tree_nets", {})[w[1]] = int(w[2])
            elif w[0] == "AREA": res["buffered_area"] = float(w[1])
            elif w[0] == "END": res["ends"].append([float(w[1]), nm(w[2]), nm(w[3])])
    json.dump(res, open(f"{out}/prelayout_sta.json", "w"), indent=1)
    print(rc, res["ws"])
    for n, v in res["cat"]["buffered"][SS].items(): print(f"{n:18s} {res['kinds'].get(n, '-'):7s}", v and f"{v['slack']:+.3f} {v['start']} -> {v['end']}")
    return any(rc.values())


if __name__ == "__main__": sys.exit(main())
