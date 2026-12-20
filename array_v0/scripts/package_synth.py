"""Copy the small result files of a synthesis-only run into reports/<run>/.
For each strategy of a SynthesisExploration run directory:
  reports/<prefix>_<strategy>/synth_stat.rpt   Yosys stat.rpt
  reports/<prefix>_<strategy>/resolved.json    resolved config of the synthesis step
  reports/<prefix>_<strategy>/metrics.json     metrics after pre-layout STA (STAPrePNR)
  reports/<prefix>_<strategy>/sta_summary.txt  LibreLane STA summary + prelayout_sta.py result
usage: package_synth.py <explore run dir> <prelayout dir> <reports dir> <prefix>
"""
import glob, json, os, shutil, sys
run, pl, rep, pre = sys.argv[1:5]
for syn in sorted(glob.glob(os.path.join(run, "*-synthesis-*"))):
    s = syn.split("-synthesis-")[1]
    sta = glob.glob(os.path.join(run, f"*-sta-{s}"))[0]
    out = os.path.join(rep, f"{pre}_{s.replace('-', '')}")
    os.makedirs(out, exist_ok=True)
    shutil.copy(os.path.join(syn, "reports", "stat.rpt"), os.path.join(out, "synth_stat.rpt"))
    shutil.copy(os.path.join(syn, "config.json"), os.path.join(out, "resolved.json"))
    json.dump(json.load(open(os.path.join(sta, "state_out.json")))["metrics"],
              open(os.path.join(out, "metrics.json"), "w"), indent=1)
    p = json.load(open(os.path.join(pl, s, "prelayout_sta.json")))
    with open(os.path.join(out, "sta_summary.txt"), "w") as f:
        f.write("LibreLane STAPrePNR (raw netlist, ideal clock, no wires)\n")
        f.write(open(os.path.join(sta, "summary.rpt")).read())
        f.write("\nscripts/prelayout_sta.py: worst setup slack (ns); raw = as synthesised, "
                "buffered = after buffer_ports + repair_design with no placement\n")
        for tag in ("raw", "buffered"):
            for c, v in p["ws"][tag].items():
                f.write(f"{tag:8s} {c:18s} all {v:8.3f}\n")
                for k, d in sorted(p["cat"][tag][c].items()):
                    f.write(f"{'':8s} {'':18s} {k:11s} {d['slack']:8.3f}  {d['start']} -> {d['end']}\n")
        f.write(f"buffered cell area: {p['buffered_area'] * 1e12:.1f} um2\n")
    print(out)
