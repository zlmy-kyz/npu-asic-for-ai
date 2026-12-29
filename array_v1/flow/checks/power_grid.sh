#!/bin/bash
# usage: power_grid.sh FINAL.odb OUT_DIR [break]
# LibreLane checks the power grid once, before placement. This repeats
# OpenROAD's check_power_grid on the finished layout, for VPWR and VGND.
# "break" (counter-example) first deletes every via on one VPWR rail.
# Writes OUT/power_grid.json; count null unless both nets were checked.
odb=$(realpath "$1"); mkdir -p "$2"; O=$(realpath "$2"); rm -f $O/*.rpt $O/power_grid.json
cat > $O/pg.tcl <<'T'
read_db $::env(ODB)
set block [ord::get_db_block]
if {$::env(BRK) eq "break"} {
  set net [$block findNet VPWR]; set ys {}
  foreach sw [$net getSWires] { foreach b [$sw getWires] { if {![$b isVia] && [$b getWireShapeType] eq "FOLLOWPIN"} { lappend ys [expr ([$b yMin]+[$b yMax])/2] } } }
  set ys [lsort -integer -unique $ys]; set y [lindex $ys [expr [llength $ys]/2]]; set n 0
  foreach sw [$net getSWires] { foreach b [$sw getWires] { if {[$b isVia] && [$b yMin] <= $y && [$b yMax] >= $y} { odb::dbSBox_destroy $b; incr n } } }
  puts "NOTE $n vias on the VPWR rail at y=$y (dbu) deleted"
}
foreach n {VPWR VGND} {
  if {[catch {check_power_grid -net $n -error_file $::env(O)/$n.rpt} e]} { puts "PG $n FAIL $e" } else { puts "PG $n OK" }
}
puts "PG_DONE"
T
ODB=$odb O=$O BRK="$3" /foss/tools/openroad-librelane/bin/openroad -exit -no_splash $O/pg.tcl > $O/power_grid.log 2>&1; rc=$?
cat $O/power_grid.log
python3 - $O $rc $odb <<'P'
import hashlib, json, os, re, sys
o, rc, odb = sys.argv[1:]; t = open(o + "/power_grid.log").read(); r = {}
for n, s in re.findall(r"^PG (VPWR|VGND) (OK|FAIL)", t, re.M):
    f = f"{o}/{n}.rpt"; k = open(f).read().count("bbox =") if os.path.exists(f) else 0
    r[n] = 0 if s == "OK" and not k else max(k, 1)
done = rc == "0" and "PG_DONE" in t and len(r) == 2
json.dump({"count": sum(r.values()) if done else None, "complete": done, "nets": r, "odb_sha256": hashlib.sha256(open(odb, "rb").read()).hexdigest()}, open(o + "/power_grid.json", "w"), indent=1)
print("power_grid count", sum(r.values()) if done else None, r)
P
