# re-extract from the delivered DEF; FILL (optional) = file of "layer x1 y1 x2 y2" (dbu 1 nm) added as grounded VGND metal
set P /foss/pdks/ihp-sg13g2/libs.ref/ez130_8t/lef
read_lef $P/ez130_sg13g2_tech.lef
read_lef $P/ez130_8t.lef
read_def $::env(W)/in/pe_array.def
set block [ord::get_db_block]; set tech [ord::get_db_tech]
puts "DBU [$block getDbUnitsPerMicron]"
if {[info exists ::env(FILL)] && $::env(FILL) ne ""} {
  set net [$block findNet VGND]
  set sw [odb::dbSWire_create $net ROUTED]
  set h [open $::env(FILL)]; set n 0
  foreach n8 {Metal1 Metal2 Metal3 Metal4 Metal5 TopMetal1 TopMetal2} { set L($n8) [$tech findLayer $n8] }
  while {[gets $h l] >= 0} {
    lassign $l ly a b c d
    odb::dbSBox_create $sw $L($ly) $a $b $c $d STRIPE; incr n
  }
  close $h; puts "added $n fill shapes as VGND"
}
define_process_corner -ext_model_index 0 CURRENT_CORNER
set_extraction_rules_file $::env(RULES)
extract_parasitics -lef_res
write_spef $::env(OUTSPEF)
exit
