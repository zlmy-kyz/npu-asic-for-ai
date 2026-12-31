read_db runs/trial_c_p3/01-openroad-globalrouting/npu_top.odb
set f [open runs/trial_c/sta/bb.txt w]
foreach n [[ord::get_db_block] getNets] { if {[string match "*POWER*" [$n getSigType]]||[string match "*GROUND*" [$n getSigType]]} continue; set b [$n getTermBBox]; puts $f "[$n getName] [$n getSigType] [$b xMin] [$b yMin] [$b xMax] [$b yMax]" }
close $f
