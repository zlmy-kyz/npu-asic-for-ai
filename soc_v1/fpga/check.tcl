# check.tcl : M7 of soc_v1, what the finished layout has to fulfil. Needs an open design and flow.tcl.
#   ck_cross  every path between the two clocks is one of the table of the spec ("每组信号怎么跨"), is
#             held to the delay written there, and report_cdc finds nothing critical. Also after synthesis.
#   ck_all    that, and timing, exceptions, clocks of the NPU, routing. After routing, at the real clocks.
# Lines "M7 ok ..." and "M7 BAD ...". Both return the number of BAD lines.
# The table is written here once more, from the spec, not taken from the constraint file.
set CK_MAX [expr {[info exists CK_MAX] ? $CK_MAX : 6.45}]
set CK_TABLE {
  {u_soc/u_cdc/u_(apb|req|done)/s_tog_reg}            {u_soc/u_cdc/u_\1/u_req/s_reg\[0\].*}   6.45 {toggle, request}
  {u_soc/u_cdc/u_(apb|req|done)/d_tog_reg}            {u_soc/u_cdc/u_\1/u_ack/s_reg\[0\].*}   6.45 {toggle, answer}
  {u_soc/u_cdc/u_(apb|req|done)/s_hold_reg\[\d+\]}    {u_soc/u_cdc/u_\1/d_data_reg\[\d+\]}    10.0 {data of a handshake}
  {u_soc/u_cdc/u_(apb)/d_hold_reg\[\d+\]}             {u_soc/u_cdc/u_\1/s_ret_reg\[\d+\]}     10.0 {data of the answer}
  {u_soc/u_cdc/u_(wr|rd)/w_gray_reg\[\d+\]}           {u_soc/u_cdc/u_\1/u_w2r/s_reg\[0\].*}   6.45 {write counter of a FIFO}
  {u_soc/u_cdc/u_(wr|rd)/r_gray_reg\[\d+\]}           {u_soc/u_cdc/u_\1/u_r2w/s_reg\[0\].*}   6.45 {read counter of a FIFO}
  {u_soc/u_cdc/u_(wr|rd)/mem_reg.*}                   {u_soc/u_cdc/u_\1/r_data_reg\[\d+\]}    10.0 {data of a FIFO}
  {u_soc/u_npu/u_regs/(irq)_reg}                      {u_soc/u_cdc/u_irq/s_reg\[0\].*}        6.45 {interrupt}
  {u_soc/(rst)_cdc_reg}                               {u_soc/u_cdc/u_n_up/s\d_reg}                6.45 {reset}
  {u_soc/u_cdc/(n_rst_n)_reg}                         {u_soc/u_cdc/u_c_up/s_reg\[0\].*}       6.45 {reset is over}
}
# how many endpoints each row must have: apb, req, done; 41 + 38 + 1 without the 5 address bits that
# nobody uses or that are always 0 (paddr 1:0, m_req_addr 2:0); 32; twice 5; 64 + 65; 1; 3 stages; 1
set CK_COUNT {3 3 75 32 10 10 129 1 3 1}
# the clock of the NPU: clk_npu_u, in the version with the MMCM (slide) Vivado calls it clk_npu_u_1
proc ck_npu {} { return [get_property NAME [get_clocks -of_objects [get_pins u_bck_npu/O]]] }
proc ck {ok text} { puts "M7 [expr {$ok ? {ok } : {BAD}}] $text"; if {!$ok} { incr ::ck_bad } }

# the first line of every kind, a kind is a pair of names without the numbers
proc ck_first {said a b} { upvar $said s; regsub -all {\d+} "$a $b" # k; if {[info exists s($k)]} { return 0 }; set s($k) 1; return 1 }

proc ck_cross {} {
  global CK_TABLE CK_COUNT AP_OUT; set ::ck_bad 0
  array set n {}; array set worst {}; set strange 0; set loose 0; set total 0; array set said {}
  set N [ck_npu]
  foreach {f t} [list clk_u $N $N clk_u] {
    set ps [get_timing_paths -quiet -from [get_clocks $f] -to [get_clocks $t] -max_paths 5000 -nworst 1]
    foreach p $ps {
      incr total
      set a [string range [get_property STARTPOINT_PIN $p] 0 end]; set a [string range $a 0 [string last / $a]-1]
      set b [string range [get_property ENDPOINT_PIN $p] 0 end];   set b [string range $b 0 [string last / $b]-1]
      set hit -1; set i 0
      foreach {ra rb lim what} $CK_TABLE {
        if {[regexp "^${ra}(_replica\\S*)?\$" $a -> key]} {
          if {[regexp "^[string map [list {\1} $key] $rb]\$" $b]} { set hit $i; break }
        }
        incr i
      }
      if {$hit < 0} { incr strange; if {[ck_first said $a $b]} { puts "M7     not in the table: $a -> $b, slack [get_property SLACK $p]" }; continue }
      incr n($hit)
      set s [get_property SLACK $p]; if {![info exists worst($hit)] || $s < $worst($hit)} { set worst($hit) $s }
      set lim [lindex $CK_TABLE [expr {4*$hit+2}]]
      if {![string match "*MaxDelay*datapath_only*" [get_property EXCEPTION $p]] || [get_property REQUIREMENT $p] > $lim+0.001} {
        incr loose; if {[ck_first said $a $b]} { puts "M7     held to '[get_property EXCEPTION $p]' [get_property REQUIREMENT $p] ns instead of $lim: $a -> $b" }
      }
    }
  }
  ck [expr {$strange == 0}] "paths between the clocks: $total endpoints, $strange not in the table of the spec"
  ck [expr {$loose == 0}] "each with its set_max_delay -datapath_only, $loose without or with more time"
  set i 0
  foreach {ra rb lim what} $CK_TABLE c $CK_COUNT {
    set m [expr {[info exists n($i)] ? $n($i) : 0}]; set w [expr {[info exists worst($i)] ? $worst($i) : "-"}]
    ck [expr {$m == $c && $w ne "-" && $w >= 0}] [format "%-26s %3d endpoints of %3d, %5.2f ns, slack %s" $what $m $c $lim $w]; incr i
  }
  # Both clocks come from clk125, so Vivado takes them for related and report_cdc leaves the paths between
  # them out without a word. For the report only they are called asynchronous; then the constraints are read again
  set_clock_groups -name ck_tmp -asynchronous -group [get_clocks clk_u] -group [get_clocks $N]
  set r [report_cdc -details -return_string]; set fh [open [file join $AP_OUT cdc_details.rpt] w]; puts $fh $r; close $fh
  reset_timing; read_xdc [file join $::AP_ROOT fpga pynq_z2.xdc]
  array unset ids; array set ids {}; set crit 0; set odd 0; set rows 0; set dir 0
  foreach l [split [string map {"\r" ""} $r] "\n"] {
    if {[regexp {^Source Clock: (clk_u|clk_npu_u\S*)$} $l -> dir]} { continue }; if {[regexp {^Source Clock:} $l]} { set dir 0 }
    if {![regexp {^\s*\d+\s+(CDC-\d+)\s+(Critical|Warning|Info)\s} $l -> id sev]} { continue }
    incr ids($sev,$id); if {$dir ne "0"} { incr rows }
    if {$sev eq "Critical"} { incr crit; puts "M7     $l" }
    # a warning is fine if it is the structure that is meant: CDC-6 a gray counter, CDC-15 data that stands still
    if {$sev eq "Warning"} {
      set e [lindex $l end]; set e [string range $e 0 [string last / $e]-1]
      if {!($id eq "CDC-6" && [regexp {u_cdc/u_(wr|rd)/u_(w2r|r2w)/s_reg} $e]) && !($id eq "CDC-15" && [regexp {u_cdc/(u_(apb|req|done)/(d_data|s_ret)|u_(wr|rd)/r_data)_reg} $e])} { incr odd; puts "M7     $l" }
    }
  }
  foreach k [lsort [array names ids]] { puts "M7     report_cdc $k: $ids($k)" }
  ck [expr {$rows > 200}] "report_cdc looked at $rows crossings between the two clocks"
  ck [expr {$crit == 0}] "report_cdc: $crit critical"
  ck [expr {$odd == 0}] "report_cdc: $odd warnings that are not a gray counter or data of a handshake or FIFO"
  return $::ck_bad
}

proc ck_all {{mhz 155} {npu 100}} {
  global AP_OUT; set bad [ck_cross]; set ::ck_bad $bad
  foreach {c f} [list clk_u $mhz [ck_npu] $npu] {
    set per [get_property PERIOD [get_clocks $c]]
    ck [expr {abs(1000.0/$per - $f) < 0.05}] "$c: $per ns, $f MHz"
    foreach {t o} {setup max hold min} {
      set p [get_timing_paths -quiet -group $c -delay_type $o -max_paths 1]
      ck [expr {[get_property SLACK $p] >= 0}] "$c: $t [get_property SLACK $p] ns"
    }
  }
  set r [report_timing_summary -return_string -max_paths 1 -check_timing_verbose]; set fh [open [file join $AP_OUT m7_summary.rpt] w]; puts $fh $r; close $fh
  ck [regexp {All user specified timing constraints are met} $r] "Vivado: all timing constraints met, pulse widths as well"
  # every "There are N" of a section; the ports with a false path are the slow pins: 4 buttons, 2 switches and
  # the serial input, 4 LEDs and the serial output
  array set may {no_input_delay 7 no_output_delay 5}
  foreach w {no_clock constant_clock pulse_width_clock unconstrained_internal_endpoints no_input_delay no_output_delay multiple_clock generated_clocks loops partial_input_delay partial_output_delay latch_loops} {
    set i [string last "checking $w\n" [string map {"\r" ""} $r]]; set m {}; set slow 0
    if {$i >= 0} {
      set j [string first "checking " [string map {"\r" ""} $r] [expr {$i+9}]]; set z [string range [string map {"\r" ""} $r] $i [expr {$j < 0 ? $i+900 : $j}]]
      foreach {all num rest} [regexp -all -inline -line {^\s*There (?:are|is) (\d+) (.*)$} $z] { if {[string match "*but user has a false path*" $rest]} { set slow $num } else { lappend m $num } }
    }
    ck [expr {[llength $m] && [lindex [lsort -integer $m] end] == 0 && $slow == ([info exists may($w)] ? $may($w) : 0)}] "check_timing $w: $m[expr {$slow ? ", slow pins with a false path: $slow" : ""}]"
  }
  set r [report_bus_skew -return_string]; set fh [open [file join $AP_OUT bus_skew.rpt] w]; puts $fh $r; close $fh
  set sl {}; foreach {all s} [regexp -all -inline -line {^Slack \((?:MET|VIOLATED)\) :\s+(-?[\d.]+)ns} $r] { lappend sl $s }
  ck [expr {[llength $sl] == 4 && [lindex [lsort -real $sl] 0] >= 0}] "bus skew of the 4 counters, slack: $sl"
  # exceptions: two false paths for the slow pins, 19 delays, 4 bus skews, nothing else
  set x [report_exceptions -return_string]; set fh [open [file join $AP_OUT exceptions.rpt] w]; puts $fh $x; close $fh
  set y [split [string map {"\r" ""} [write_xdc -quiet -force -exclude_physical [file join $AP_OUT m7.xdc]; set fh [open [file join $AP_OUT m7.xdc] r]; set z [read $fh]; close $fh; set z]] "\n"]
  array set k {false 0 max 0 skew 0 multi 0 groups 0 min 0}
  foreach l $y { foreach {a b} {false set_false_path max set_max_delay skew set_bus_skew multi set_multicycle_path groups set_clock_groups min set_min_delay} { if {[string match "$b *" $l]} { incr k($a) } } }
  ck [expr {$k(false) == 2 && $k(max) == 19 && $k(skew) == 4 && !$k(multi) && !$k(groups) && !$k(min)}] "exceptions: false_path $k(false), max_delay $k(max), bus_skew $k(skew), multicycle $k(multi), clock_groups $k(groups), min_delay $k(min)"
  # every register of the NPU on clk_npu, and none of the rest but the half of npu_cdc
  foreach c [get_cells -quiet -of_objects [get_pins -quiet -leaf -of_objects [get_nets -segments clk_npu] -filter {DIRECTION == IN}]] { set on($c) 1 }
  set all 0; set off 0
  foreach c [get_cells -hier -filter {NAME =~ u_soc/u_npu/* && (REF_NAME =~ FD* || REF_NAME =~ RAMB* || REF_NAME =~ RAMD* || REF_NAME =~ RAMS* || REF_NAME =~ SRL*)}] { incr all; if {![info exists on($c)]} { incr off } }
  set other 0; foreach c [array names on] { if {![string match u_soc/u_npu/* $c] && ![string match u_soc/u_cdc/* $c]} { incr other; if {$other < 5} { puts "M7     on clk_npu: $c" } } }
  ck [expr {$all > 13000 && $off == 0 && $other == 0}] "clocked cells of the NPU: $all, not on clk_npu: $off; others on clk_npu: $other"
  ck [expr {[sk_bad_routes] == 0}] "nets not routed: [sk_bad_routes]"
  ck [expr {![llength [get_cells -quiet -hier -filter {REF_NAME =~ LD*}]]}] "latches: [llength [get_cells -quiet -hier -filter {REF_NAME =~ LD*}]]"
  set d [report_drc -return_string]; set fh [open [file join $AP_OUT drc.rpt] w]; puts $fh $d; close $fh
  ck [expr {![regexp {\|\s*(Error|Critical Warning)\s*\|} $d]}] "DRC: no error and no critical warning"
  puts "M7 [expr {$::ck_bad ? {FAILED} : {PASS}}] $::ck_bad"
  return $::ck_bad
}
