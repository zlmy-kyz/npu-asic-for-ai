# hold.tcl BITFILE SECONDS : loads a bitstream like program.tcl and tells whether the board keeps
# its power. Bits 31..24 of REBOOT_STATUS are free for software and only cleared by a power-on
# reset: if the mark is gone, the supply of the board has broken down.
connect
after 1000
targets -set -nocase -filter {name =~ "APU*"}
mwr -force 0xF8000008 0xDF0D
mwr -force 0xF8000258 0xA5000000
targets -set -nocase -filter {name =~ "xc7z020*"}
if {[catch {
  fpga -f [lindex $argv 0]
  after [expr {1000 * [lindex $argv 1]}]
  puts "HOLD [fpga -state]"
  targets -set -nocase -filter {name =~ "APU*"}
  set m [mrd -force -value 0xF8000258]
  puts "HOLD mark [format 0x%08X $m]: [expr {($m >> 24) == 0xA5 ? {power was never lost} : {POWER WAS LOST}}]"
} e]} { puts "HOLD failed, [string range $e 0 90]" }
exit
