# impl.tcl : synthesis, placement, routing and bitstream of the SoC at 8000 / DIV8 MHz with the
# plain flow (ap_impl) of fpga/flow.tcl. In a folder made by setup.sh:
#   vivado -mode batch -source impl.tcl -tclargs DIV8 [PLACE]          DIV8 = 80: 100 MHz
# Do not use fpga/build.bat for that: cmd splits "div8=80" at the "=", build.tcl then does not
# see the parameters and quietly builds the default, 160 MHz.
set div8  [lindex $argv 0]
set place [expr {[llength $argv] > 1 ? [lindex $argv 1] : "Explore"}]
if {![string is integer -strict $div8]} { puts "FAILED usage"; exit 1 }
source [file join [pwd] fpga flow.tcl]
ap_synth 3 $div8
ap_impl $place
ap_report
foreach c [get_clocks] { puts "CLOCK $c [get_property PERIOD $c] ns" }
puts "DONE wns [ap_wns] whs [ap_wns min]"
if {[ap_wns] >= 0 && [ap_wns min] >= 0} { ap_bit }
