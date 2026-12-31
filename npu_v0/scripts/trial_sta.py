"""Mid-P&R STA of npu_top at three stages of one LibreLane run, by the path classes of
prelayout_sta.py. NOT sign-off: the wires are estimates from LAYERS_RC (one set of values
for min, nom and max), so the corner is named by the cell and SRAM libraries only.

  cts      after clock tree synthesis, before any timing repair (wires from the placement)
  postcts  after the timing repair that follows the clock tree (wires from the placement)
  final    after global routing, design, antenna and timing repair (wires from the global routes)

The flip-flops and macros keep their instance names from synthesis to the end, so the pin
lists of the pre-layout run (<prelayout>/classes.tcl) are used as they are; a missing pin
stops the script.
usage (container): trial_sta.py <run[,continued run]> <prelayout dir> <out dir>
FINAL_STEP=<step> takes the final stage from another step (a separate complete global route).
A run that was continued under another tag is given as both folders; the last one that has a stage is used.
"""
import glob, json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from netlist_nv0 import PDK, SRAM
STAGES = {"cts": "openroad-cts", "postcts": "openroad-resizertimingpostcts", "final": os.environ.get("FINAL_STEP", "openroad-repairantennas-1")}
STAGES = {k: v for k, v in STAGES.items() if k in os.environ.get("STAGE", " ".join(STAGES)).split()}
CORNERS = {"ss": ("ss_1p08v_125c", "slow_1p08V_125C"), "tt": ("tt_1p20v_25c", "typ_1p20V_25C"), "ff": ("ff_1p32v_m40c", "fast_1p32V_m55C")}

TCL = r"""
define_corners $C
read_liberty -corner $C $LIB
read_liberty -corner $C $MLIB
read_db $ODB
read_sdc $SDC
set_propagated_clock [all_clocks]
foreach {l r c} $LAYERS { set_layer_rc -corner $C -layer $l -resistance $r -capacitance $c }
foreach {v r} $VIAS { set_layer_rc -corner $C -via $v -resistance $r }
set_wire_rc -corner $C -signal -layers "Metal2 Metal3 Metal4 Metal5"
set_wire_rc -corner $C -clock -layers "Metal2 Metal3 Metal4 Metal5"
if {[grt::have_routes]} { puts "VAL wires global_routes"; estimate_parasitics -global_routing } else { puts "VAL wires placement"; estimate_parasitics -placement }
source $CLASSES
set block [ord::get_db_block]
puts "VAL setup_ws [worst_slack -max]"
puts "VAL hold_ws [worst_slack -min]"
puts "VAL slew_vio [sta::max_slew_violation_count]"
puts "VAL cap_vio [sta::max_capacitance_violation_count]"
proc one {kind d name from to} {
  set p [lindex [find_timing_paths -path_delay $d -from $from -to $to -group_path_count 1] 0]
  if {$p eq ""} { puts "CAT $kind $name none"; return }
  puts "CAT $kind $name [get_property $p slack] [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]"
  set f $::OUT/$kind.$name.rpt
  report_checks -path_delay $d -from $from -to $to -format full_clock_expanded -fields {fanout cap slew} -digits 3 > $f
}
foreach n $NAMES { one setup max $n $cs($n) $ce($n) }
foreach n {sram_in sram_out_any} { one hold min $n $cs($n) $ce($n) }
one setup max reg2reg [all_registers -clock_pins] [all_registers -data_pins]
one hold min reg2reg [all_registers -clock_pins] [all_registers -data_pins]
foreach {k d} {setup max hold min} {
  one $k $d from_input [all_inputs -no_clocks] [concat [all_registers -data_pins] [all_outputs]]
  one $k $d to_output [concat [all_registers -clock_pins] [all_inputs -no_clocks]] [all_outputs]
}
# same path as before the layout: same start and end pins
foreach {n s e} $SAME { one setup max same_$n [get_pins $s] [get_pins $e] }
foreach d {max min} { report_checks -path_delay $d -format full_clock_expanded -fields {fanout cap slew} -digits 3 -group_path_count 5 > $OUT/worst5_$d.rpt }
# worst slack of every end point (setup and hold)
foreach {d t} {max SEND min HEND} { foreach p [find_timing_paths -path_delay $d -group_path_count 100000 -slack_max [expr {$d eq "max" ? 1.5 : 0.1}]] { puts "$t [get_property $p slack] [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]" } }
report_check_types -max_slew -max_capacitance -violators -max_count 100000 -digits 3 > $OUT/drv.rpt
# worst slew of the SRAM input pins against the limit in the library
foreach p $memin { set s 0; foreach e {rise fall} { set x [get_property $p slew_max_$e]; if {[string is double -strict $x] && $x > $s} { set s $x } }; puts "MSLEW $s [get_full_name $p]" }
# SRAM reads: the worst path of each macro, and the net it takes
foreach m [$block getInsts] { if {![[$m getMaster] isBlock]} { continue }
  set esc [$m getName]
  puts "MACRO $esc [ord::dbu_to_microns [[$m getBBox] xMin]] [ord::dbu_to_microns [[$m getBBox] yMin]] [ord::dbu_to_microns [[$m getBBox] xMax]] [ord::dbu_to_microns [[$m getBBox] yMax]] [$m getOrient]"
}
foreach pin $cs(sram_out) { set m [regsub {/A_CLK$} $pin ""]
  set f $OUT/read.[string map {\\ "" . _ \[ "" \] ""} $m].rpt
  report_checks -path_delay max -from [get_pins $pin] -to $ce(sram_out) -format full_clock_expanded -fields {fanout cap slew} -digits 4 > $f
  foreach p [find_timing_paths -path_delay max -from [get_pins $pin] -to $ce(sram_out) -group_path_count 100000] { puts "READ [get_property $p slack] [get_full_name [get_property $p startpoint]] [get_full_name [get_property $p endpoint]]" }
}
# length of the data nets from the SRAM output to the flip-flop: half perimeter of the pins, and of the global routes
foreach m [$block getInsts] { if {![[$m getMaster] isBlock]} { continue }
  foreach t [$m getITerms] { set pn [[$t getMTerm] getName]; if {![string match A_DOUT* $pn]} { continue }
    set n [$t getNet]; set len 0; set hops 0; set todo [list $n]
    while {[llength $todo]} { set n [lindex $todo 0]; set todo [lrange $todo 1 end]; incr hops
      set b [$n getTermBBox]; set len [expr {$len + [ord::dbu_to_microns [expr {[$b dx] + [$b dy]}]]}]
      foreach u [$n getITerms] { if {[$u isInputSignal] && [string match BUF* [[[$u getInst] getMaster] getName]]} { set o [[$u getInst] getFirstOutput]; if {$o ne "NULL"} { lappend todo [$o getNet] } } } }
    puts "DLEN [$m getName] $pn $len $hops" } }
# cells by kind: names given by the repair steps
array set cnt {}; array set ar {}
foreach i [$block getInsts] { set n [$i getName]; set m [$i getMaster]; if {[$m isBlock]} { set k macro } elseif {[string match ANTENNA* [$m getName]]} { set k antenna } elseif {[string match clk* $n] || [string match delaybuf* $n]} { set k clock } elseif {[string match hold* $n]} { set k hold } elseif {[regexp {^(rebuffer|wire|max_cap|max_length|fanout|load_slew|input|output|split|clone|place|max_)} $n -> k]} { } elseif {[string match WELLTAP* [$m getName]]} { set k tap } elseif {[string match BUF* [$m getName]]} { set k otherbuf } else { set k logic }
  incr cnt($k); if {![info exists ar($k)]} { set ar($k) 0 }; set ar($k) [expr {$ar($k) + double([$m getWidth]) * [$m getHeight]}] }
set u [expr {double([[ord::get_db_tech] getDbUnitsPerMicron])**2}]
foreach k [lsort [array names cnt]] { puts "CELLS $k $cnt($k) [expr {$ar($k) / $u}]" }
# clock arrivals without derate, as in array_v1/flow/sta_signoff.tcl
set_timing_derate -early 1.0
set_timing_derate -late 1.0
set h [open $OUT/clock_arrival.rpt w]
foreach p [all_registers -clock_pins] { set a [get_property $p arrival_max_rise]; if {![string is double -strict $a] || abs($a) > 1e6} { puts "NOARRIVAL [get_full_name $p]"; continue }; puts $h "$a [get_full_name $p]" }
close $h
puts "VAL done 1"
exit
"""


def main():
    runs = [os.path.abspath(x) for x in sys.argv[1].split(",")]; run = runs[0]; pre, out = map(os.path.abspath, sys.argv[2:4]);
    find = lambda pat: [f for x in reversed(runs) for f in sorted(glob.glob(f"{x}/{pat}"))]
    r = json.load(open(f"{run}/resolved.json"))
    P = json.load(open(f"{pre}/prelayout_sta.json"))
    syn = lambda d: re.sub(r"^/\*.*?\*/|src = .*", "", open([f for f in glob.glob(f"{d}/06-*/*.nl.v") if "hierarchy" not in f][0]).read(), flags=re.M | re.S)
    assert syn(run) == syn(os.path.dirname(pre)), "the pre-layout numbers belong to another netlist"
    lay = r["LAYERS_RC"]["*"]; via = r["VIAS_R"]["*"]
    sdc = [f for f in find("*-openroad-cts/resolved.sdc")][0]
    # start and end pin of the worst pre-layout path, for the "same path" comparison
    same = []
    for n in [x for x in ("pp_mul_m1", "pp_mul_x1", "pp_add_bias", "pp_mul3_round", "pp_round2_e4", "pp_short_r9", "ctrl", "array_acc", "array_mult", "sram_out") if x in P["kinds"] and (x != "ctrl" or "pp_mul3_round" in P["kinds"])]:
        t = open(f"{pre}/{n}.rpt").read(); esc = lambda x: x.replace("[", "\\[").replace("]", "\\]")
        s = re.search(r"Startpoint: (\S+)", t).group(1); e = re.search(r"Endpoint: (\S+)", t).group(1)
        same.append((n, "{" + esc(s) + ("/A_CLK" if "u_macro" in s else "/CK") + "}", "{" + esc(e) + "/D}"))
    jobs = []
    for st, step in STAGES.items():
        d = find(f"[0-9]*-{step}")
        d = [x for x in d if os.path.exists(f"{x}/state_out.json")]
        if not d: print("no", step); continue
        odb = json.load(open(f"{d[0]}/state_out.json"))["odb"]
        for c, (lib, mlib) in CORNERS.items():
            o = f"{out}/{st}_{c}"; os.makedirs(o, exist_ok=True)
            v = {"C": c, "LIB": f"{PDK}/ez130_8t/lib/ez130_8t_{lib}.lib.gz", "MLIB": f"{PDK}/sg13g2_sram/lib/{SRAM}_{mlib}.lib.gz", "ODB": odb, "SDC": sdc, "CLASSES": f"{pre}/classes.tcl",
                 "LAYERS": " ".join(f"{k} {x['res']} {x['cap']}" for k, x in lay.items()), "VIAS": " ".join(f"{k} {x['res']}" for k, x in via.items()),
                 "OUT": o, "NAMES": " ".join(P["kinds"])}
            open(f"{o}/run.tcl", "w").write("".join(f"set {k} {{{x}}}\n" for k, x in v.items()) + "set SAME {" + " ".join(f"{n} {s} {e}" for n, s, e in same) + "}\n" + TCL)
            jobs.append((st, c, o))
    run1 = lambda o: subprocess.Popen(["/foss/tools/openroad-librelane/bin/openroad", "-exit", "-no_init", f"{o}/run.tcl"], stdout=open(f"{o}/run.log", "w"), stderr=subprocess.STDOUT)
    par = int(os.environ.get("PAR", 4)); live = []; rc = {}
    for st, c, o in jobs:
        while sum(p.poll() is None for *_, p in live) >= par: subprocess.run(["sleep", "1"])
        live.append((st, c, run1(o)))
    for st, c, p in live: rc[f"{st}_{c}"] = p.wait()
    print(rc)
    for st, c, o in jobs:
        t = open(f"{o}/run.log").read(); assert rc[f"{st}_{c}"] == 0 and "VAL done 1" in t, f"{o}/run.log"
        print(st, c, re.findall(r"^VAL (setup_ws|hold_ws|slew_vio|cap_vio|wires) (\S+)", t, re.M))


if __name__ == "__main__": main()
