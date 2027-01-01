# program.tcl BITFILE [HZ] : loads a bitstream over JTAG with xsdb. Quicker than the hardware
# manager of Vivado, and nothing has to run on the ARM. HZ = clock of the JTAG cable, if the
# default is too much for the USB connection ("FT_Write failed: io error").
connect
after 1000
if {[llength $argv] > 1} {
  jtag targets -set -filter {level == 0}
  puts "JTAG clocks: [jtag frequency -list]"
  jtag frequency [lindex $argv 1]
  puts "JTAG clock: [jtag frequency]"
}
targets -set -nocase -filter {name =~ "xc7z020*"}
fpga -f [lindex $argv 0]
after 500
puts "PROGRAMMED [fpga -state]"
disconnect
exit
