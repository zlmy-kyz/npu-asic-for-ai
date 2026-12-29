"""Pre-layout STA of a synthesised pe_array netlist, broken down by path class.

Runs inside the IIC-OSIC-TOOLS container (needs openroad and the IHP SG13G2 PDK).
For one LibreLane synthesis step it reports, at nom_tt / nom_ss / nom_ff
(pre-layout there are no parasitics, so min / nom / max only differ in the
tech LEF, which pre-layout STA does not use):

  raw       : the netlist as Yosys wrote it, ideal clock, no wires. This is
              what LibreLane's STAPrePNR / SynthesisExploration reports.
  buffered  : the same netlist after OpenROAD repair_design with no placement
              (all wire lengths zero) and buffer_ports, i.e. only the buffering
              that the PnR flow would add anyway. Ideal clock. This removes
              the unbuffered-fanout artefacts (e.g. 256 sh enables on one
              nand2_1) that dominate the raw numbers, so strategies can be
              compared on their logic. It is an estimate, not sign-off.

Worst setup slack is given per endpoint class, register to register only
(paths from input ports, mostly rst_n, are reported apart as from_input), with the start point and the
largest fanout on the worst path of each class:
  mult   PE stage 1, endpoint prod_q          acc    PE stage 2, endpoint acc
  sh     shadow registers and out_c (load from acc, drain shift)
  ctrl   PE en/clr/last/last_q                fwd    PE a_out / b_out
  from_ctrl / from_drain : worst path that STARTS at a (merged) PE control
         FF / at the drain register, whatever its endpoint
  skew   input skew registers                 iface  interface registers
  drainc read-out control                     outport output ports
Register names come from the Q net names in the Yosys netlist.

usage (in the container):
  python3 prelayout_sta.py <synthesis step dir> <sta step dir> <out dir>
writes <out>/prelayout_sta.json and <out>/prelayout_sta.txt
"""
import glob, json, os, re, subprocess, sys

PDK = "/foss/pdks/ihp-sg13g2/libs.ref/ez130_8t"
CORNERS = {"nom_tt_1p20v_25c": "tt_1p20v_25c", "nom_ss_1p08v_125c": "ss_1p08v_125c",
           "nom_ff_1p32v_m40c": "ff_1p32v_m40c"}


def classify(q):
    q = q.lstrip("\\")
    if ".u_pe.prod" in q: return "mult"
    if ".u_pe.acc[" in q: return "acc"
    if ".u_pe.sh[" in q or ".u_pe.sh_out[" in q or q.startswith("out_c["): return "sh"
    if re.search(r"\.u_pe\.(en_out|clr_out|last_out|last_q|en_in)\b", q): return "ctrl"
    if q.startswith(("a_l[", "b_l[")): return "fwd"
    if q.startswith("g_skew["): return "skew"
    if q.startswith(("a_q[", "b_q[", "first_q", "last_q", "valid_q")): return "iface"
    if q.startswith(("u_drain.", "drain", "out_valid", "out_row")): return "drainc"
    return "other"


def main():
    syn, sta, out = sys.argv[1:4]
    os.makedirs(out, exist_ok=True)
    nl = glob.glob(os.path.join(syn, "*.nl.v"))[0]
    sdc = glob.glob(os.path.join(sta, "*tt_1p20v_25c", "resolved.sdc"))[0]
    txt = open(nl).read()
    regs = {}
    for cell, inst, body in re.findall(r"(DFF\w+)\s+(\S+)\s*\((.*?)\);", txt, re.S):
        q = re.search(r"\.Q\(([^()]*?)\)", body).group(1).strip()
        pins = ["D"]
        regs[inst.lstrip("\\")] = (classify(q), q.lstrip("\\"), pins)
    esc = lambda n: n.replace("[", "\\[").replace("]", "\\]")  # literal names for get_pins
    cats = {}
    for inst, (c, q, pins) in regs.items():
        cats.setdefault(c, []).extend(f"{esc(inst)}/{p}" for p in pins)
    names = os.path.join(out, "regnames.tcl")
    with open(names, "w") as f:
        for c, pins in cats.items():
            f.write(f"set cat({c}) {{{' '.join(pins)}}}\n")
        # start-point groups: merged PE control FFs, and the drain register
        fr = {"from_ctrl": [i for i, r in regs.items() if r[0] == "ctrl"],
              "from_drain": [i for i, r in regs.items() if r[1] == "drain"]}
        for c, insts in fr.items():
            f.write(f"set frm({c}) {{{' '.join(esc(i) + '/CK' for i in insts)}}}\n")
    def run(corner, netlist, tag, repair):
        lib = CORNERS[corner]
        tcl = [f"read_lef {PDK}/lef/ez130_sg13g2_tech.lef",
               f"read_lef {PDK}/lef/ez130_8t.lef",
               f"read_liberty {PDK}/lib/ez130_8t_{lib}.lib.gz",
               f"read_verilog {netlist}", "link_design pe_array", f"read_sdc {sdc}",
               f"source {names}",
               "set_max_fanout 10 [current_design]",
               "set_max_transition 1.0 [current_design]"]
        if repair:
            # same don't-use list as the flow, so that repair_design cannot pick a banned cell
            ban = [l.split("#")[0].strip() for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../flow/ez130_exclude.cells"))]
            tcl += [f"set_dont_use [get_lib_cells */{c}]" for c in ban if c] + ["initialize_floorplan -utilization 60 -aspect_ratio 1 -core_space 5 -site CoreSite",
                    "buffer_ports -inputs -outputs",
                    "repair_design",
                    "puts \"AREA [rsz::design_area]\"",
                    f"write_verilog {out}/buffered.nl.v"]
        tcl += [f"puts \"WS {tag} {corner} all [worst_slack -max]\"",
                "set r2r [all_registers -edge_triggered -clock_pins]",
                "set p [lindex [find_timing_paths -path_delay max -from [all_inputs] -group_path_count 1] 0]",
                f"puts \"CAT {tag} {corner} from_input [get_property $p slack] [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]\"",
                "foreach c [array names cat] {",
                "  set p [find_timing_paths -path_delay max -from $r2r -to [get_pins $cat($c)] -group_path_count 1]",
                f"  if {{[llength $p] == 0}} {{ puts \"CAT {tag} {corner} $c none\"; continue }}",
                "  set p [lindex $p 0]",
                f"  puts \"CAT {tag} {corner} $c [get_property $p slack] [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]\"",
                "}",
                "foreach c [array names frm] {",
                "  set p [find_timing_paths -path_delay max -from [get_pins $frm($c)] -group_path_count 1]",
                f"  if {{[llength $p] == 0}} {{ continue }}",
                "  set p [lindex $p 0]",
                f"  puts \"CAT {tag} {corner} $c [get_property $p slack] [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]\"",
                "}",
                "set p [find_timing_paths -path_delay max -to [get_ports out_*] -group_path_count 1]",
                f"if {{[llength $p]}} {{ set p [lindex $p 0]; puts \"CAT {tag} {corner} outport [get_property $p slack] [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]\" }}",
                f"puts \"DRV {tag} {corner} slew [sta::max_slew_violation_count] cap [sta::max_capacitance_violation_count]\"",
                f"report_checks -path_delay max -fields {{fanout cap slew}} -digits 3 > {out}/{tag}.{corner}.max.rpt",
                "exit"]
        tf = os.path.join(out, f"{tag}.{corner}.tcl")
        open(tf, "w").write("\n".join(tcl) + "\n")
        lg = os.path.join(out, f"{tag}.{corner}.log")
        with open(lg, "w") as lf:
            rc = subprocess.call(["/foss/tools/openroad-librelane/bin/openroad", "-exit", "-no_init", tf], stdout=lf, stderr=subprocess.STDOUT)
        return rc, lg

    logs = []; rc = 0
    # buffer once, in the worst corner (ss), then time that netlist in every corner
    r, lg = run("nom_ss_1p08v_125c", nl, "buffered", True); rc |= r; logs.append(lg)
    for corner in CORNERS:
        r, lg = run(corner, nl, "raw", False); rc |= r; logs.append(lg)
        if corner != "nom_ss_1p08v_125c":
            r, lg = run(corner, os.path.join(out, "buffered.nl.v"), "buffered", False); rc |= r; logs.append(lg)
    log = os.path.join(out, "prelayout_sta.log")
    with open(log, "w") as f:
        for lg in logs: f.write(open(lg).read())
    res = {"rc": rc, "ws": {}, "cat": {}, "drv": {}}
    for line in open(log):
        w = line.split()
        if not w: continue
        if w[0] == "WS": res["ws"].setdefault(w[1], {})[w[2]] = float(w[4])
        elif w[0] == "CAT" and w[4] != "none":
            sp = w[5].rsplit("/", 1)[0]; ep = w[6].rsplit("/", 1)[0]
            res["cat"].setdefault(w[1], {}).setdefault(w[2], {})[w[3]] = {
                "slack": float(w[4]), "start": regs.get(sp, (None, w[5]))[1],
                "end": regs.get(ep, (None, w[6]))[1]}
        elif w[0] == "DRV": res["drv"].setdefault(w[1], {})[w[2]] = {"slew": int(w[4]), "cap": int(w[6])}
        elif w[0] == "AREA": res["buffered_area"] = float(w[1])
    json.dump(res, open(os.path.join(out, "prelayout_sta.json"), "w"), indent=1)
    print(json.dumps({k: res[k] for k in ("rc", "ws")}))
    return rc


if __name__ == "__main__":
    sys.exit(main())
