# Power grid of npu_top: LibreLane's default core grid (same as array v1) plus grids for the
# SRAM macros. Their power pins are Metal4 stripes (VDD!, VDDARRAY!, VSS!), which the default
# macro grid (TopMetal1 to TopMetal2 only) does not reach.
#   not rotated: the pins run vertically; Metal5 stripes across them, then up to TopMetal1
#   rotated:     the pins run horizontally; TopMetal1 stripes cross them directly
# The macro part follows advanced-projects/asic/pnr/pdn.tcl.
set f [open $::env(SCRIPTS_DIR)/openroad/common/pdn_cfg.tcl]; set text [read $f]; close $f
set mark "define_pdn_grid \\\n    -macro"
if { [regexp -all "define_pdn_grid \\\\\n    -macro" $text] != 1 } { error "pdn_cfg.tcl has changed: macro grid not found exactly once" }
eval [string range $text 0 [expr [string first $mark $text] - 1]]

define_pdn_grid -macro -name sram_r0 -voltage_domain CORE -orient {R0 R180 MX MY} -halo {2 2} -default -grid_over_pg_pins
add_pdn_stripe -grid sram_r0 -layer Metal5 -width 2.4 -pitch 18 -offset 4 -spacing 6.6 -starts_with POWER
add_pdn_connect -grid sram_r0 -layers {Metal4 Metal5}
add_pdn_connect -grid sram_r0 -layers {Metal5 TopMetal1}
define_pdn_grid -macro -name sram_r90 -voltage_domain CORE -orient {R90 R270 MXR90 MYR90} -halo {2 2} -default -grid_over_pg_pins
add_pdn_stripe -grid sram_r90 -layer TopMetal1 -width 2.4 -pitch 18 -offset 4 -spacing 6.6 -starts_with POWER
add_pdn_connect -grid sram_r90 -layers {Metal4 TopMetal1}
add_pdn_connect -grid sram_r90 -layers {TopMetal1 TopMetal2}
