"""Clock arrival of the flip-flops and the SRAM macros, slow corner, wires estimated from the placement.
usage (container): clock_spread.py <run> <odb>   (uses resolved.json and the sdc of the CTS step of the run)"""
import glob, json, os, subprocess, sys, tempfile
run, odb = map(os.path.abspath, sys.argv[1:3]); r = json.load(open(f"{run}/resolved.json")); T = tempfile.mkdtemp()
P = "/foss/pdks/ihp-sg13g2/libs.ref"; sdc = glob.glob(f"{run}/*openroad-cts/resolved.sdc")[0]
open(f"{T}/a.tcl", "w").write(f"""read_liberty {P}/ez130_8t/lib/ez130_8t_ss_1p08v_125c.lib.gz
read_liberty {P}/sg13g2_sram/lib/RM_IHPSG13_1P_1024x64_c2_bm_bist_slow_1p08V_125C.lib.gz
read_db {odb}
read_sdc {sdc}
set_propagated_clock [all_clocks]
""" + "".join(f"set_layer_rc -layer {l} -resistance {x['res']} -capacitance {x['cap']}\n" for l, x in r["LAYERS_RC"]["*"].items())
 + "".join(f"set_layer_rc -via {v} -resistance {x['res']}\n" for v, x in r["VIAS_R"]["*"].items()) + """set_wire_rc -signal -layers "Metal2 Metal3 Metal4 Metal5"
set_wire_rc -clock -layers "Metal2 Metal3 Metal4 Metal5"
estimate_parasitics -placement
puts "WS [worst_slack -max] slew [sta::max_slew_violation_count] cap [sta::max_capacitance_violation_count]"
set_timing_derate -early 1.0
set_timing_derate -late 1.0
foreach p [all_registers -clock_pins] { puts "CLK [get_property $p arrival_max_rise] [get_full_name $p]" }
exit
""")
t = subprocess.run(["/foss/tools/openroad-librelane/bin/openroad", "-exit", "-no_init", f"{T}/a.tcl"], capture_output=True, text=True).stdout
c = [(float(l.split()[1]), l.split()[2]) for l in t.splitlines() if l.startswith("CLK ")]; f = sorted(x for x, n in c if n.endswith("/CK")); m = sorted(x for x, n in c if n.endswith("A_CLK"))
assert len(m) == 6 and len(f) > 1000, t[-2000:]
print(f"{os.path.basename(run)}: {len(f)} flip-flops {f[0]:.3f} .. {f[-1]:.3f}, spread {f[-1] - f[0]:.3f}; SRAM {m[0]:.3f} .. {m[-1]:.3f};", [l for l in t.splitlines() if l.startswith("WS")][0])
