"""Collect Yosys stat area/cells, latch report and resolved SYNTH_STRATEGY from LibreLane synth-only runs.
usage: synth_area.py <run_dir>...  -> CSV"""
import json, os, re, sys, glob
print("run,strategy,period,area_um2,cells,ff_count,ff_area,latch")
for r in sys.argv[1:]:
    st = glob.glob(os.path.join(r, '*-yosys-synthesis'))[0]
    rpt = open(os.path.join(st, 'reports', 'stat.rpt')).read()
    area = float(re.search(r"Chip area for module .*?: ([\d.]+)", rpt).group(1))
    cells = int(re.search(r"^\s+(\d+)\s+\S+\s+cells$", rpt, re.M).group(1))
    ffn = 0; ffa = 0.0
    for m in re.finditer(r"^\s+(\d+)\s+([\d.Ee+]+)\s+(sky130_fd_sc_hd__\w*df\w*)$", rpt, re.M):
        ffn += int(m.group(1)); ffa += float(m.group(2))
    lat = open(os.path.join(st, 'reports', 'latch.rpt')).read().strip().replace('\n', ' ')
    c = json.load(open(os.path.join(r, 'resolved.json')))
    print(f"{os.path.basename(r)},{c['SYNTH_STRATEGY']},{c['CLOCK_PERIOD']},{area:.1f},{cells},{ffn},{ffa:.1f},\"{lat}\"")
