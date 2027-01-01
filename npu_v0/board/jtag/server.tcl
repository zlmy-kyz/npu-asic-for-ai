# server.tcl PORT : lets pynq.py (same folder) reach the PYNQ-Z2 over JTAG. For xsdb of
# Vivado 2019.2; the board boots in JTAG mode, nothing runs on the ARM.
# One request per line, one answer per line, "ok VALUE" or "error TEXT":
#   start BITFILE     clock, bitstream, reset of the PL
#   r ADDR            32-bit read           w ADDR VALUE      32-bit write
#   load FILE ADDR N  N words from a file   save FILE ADDR N  N words to a file
#   quit
# Do not read the AFI registers (0xF8008000) before the PL runs: without the clock of the
# HP port the read never ends and the whole debug port hangs until "rst -system".
set port [lindex $argv 0]

proc setreg {a v} { mwr -force $a $v }
proc reg {a} { return [mrd -force -value $a] }

# {time of the PC in us, global timer}: the quickest of 20 reads, time from its middle
proc timer {} {
  set best 1e9
  for {set i 0} {$i < 20} {incr i} {
    set t0 [clock microseconds]; set v [reg 0xF8F00200]; set d [expr {[clock microseconds] - $t0}]
    if {$d < $best} { set best $d; set r [list [expr {$t0 + $d / 2.0}] $v] }
  }
  return $r
}

proc start {bit} {
  targets -set -nocase -filter {name =~ "*A9*#0"}
  catch {stop}                                  ;# it must not touch the on-chip memory
  targets -set -nocase -filter {name =~ "APU*"}
  # crystal: the PLLs must be at 26 x 50 MHz, as the boot ROM leaves them. The global timer
  # counts at half the clock of the CPU, which is the ARM PLL / 4 here.
  if {([reg 0xF8000100] & 0x7F000) != 0x1A000 || ([reg 0xF8000108] & 0x7F000) != 0x1A000 \
      || ([reg 0xF8000120] & 0x3F30) != 0x0400} { error "unexpected clock settings, switch the board off and on" }
  setreg 0xF8F00208 1
  lassign [timer] t0 a; after 3000; lassign [timer] t1 b
  set half [expr {double(($b - $a) & 0xFFFFFFFF) / ($t1 - $t0)}]
  set pll [expr {$half * 8}]
  setreg 0xF8000008 0xDF0D                      ;# unlock the system registers
  setreg 0xF8000240 0xF                         ;# PL in reset
  setreg 0xF8000170 0x00100D00                  ;# FCLK0 = IO PLL / 13
  fpga -f $bit
  if {!([reg 0xF800700C] & 4)} { error "the PL is not configured" }
  setreg 0xF8000900 0xF                         ;# level shifters between ARM and PL
  setreg 0xF8000240 0
  after 100
  return [format %.2f [expr {$pll / 13}]]
}

proc handle {line} {
  switch -- [lindex $line 0] {
    start { return [start [lindex $line 1]] }
    r     { return [reg [lindex $line 1]] }
    w     { setreg [lindex $line 1] [lindex $line 2]; return 0 }
    load  { mwr -force -bin -file [lindex $line 1] [lindex $line 2] [lindex $line 3]; return 0 }
    save  { mrd -force -bin -file [lindex $line 1] [lindex $line 2] [lindex $line 3]; return 0 }
    default { error "unknown request" }
  }
}

proc serve {s} {
  if {[gets $s line] < 0} { if {[eof $s]} { set ::done 1 }; return }
  if {$line eq "quit"} { set ::done 1; return }
  if {[catch {handle $line} r]} { puts $s "error [string map {\n { }} $r]" } else { puts $s "ok $r" }
}

connect
after 1000
targets -set -nocase -filter {name =~ "APU*"}
socket -server {apply {{s host p} { fconfigure $s -buffering line -translation lf; fileevent $s readable [list serve $s] }}} -myaddr 127.0.0.1 $port
puts "READY"; flush stdout
after 600000 {set done 1}                       ;# never stay behind
vwait done
disconnect
exit
