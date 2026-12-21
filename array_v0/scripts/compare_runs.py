"""Side-by-side table of full-flow runs (spec v0.3, three flow groups at one period).

Per run (LibreLane run dir): setup / hold worst slack in all 9 corners, max slew
and max cap violation counts in all 9 corners, antenna violations and diode
count, die, post-layout stdcell area and utilisation, wall time
(flow/logs/<tag>.time) and exit code (flow/logs/<tag>.exit), plus the sign-off
verdict of summarize_array.py.

usage: compare_runs.py <run dir>... [--md]   (run from array_v0/flow)
"""
import json, os, subprocess, sys

C9 = [p + c for p in ("min_", "nom_", "max_") for c in ("tt_025C_1v80", "ss_100C_1v60", "ff_n40C_1v95")]


def rd(p, d="?"):
    return open(p).read().strip() if os.path.exists(p) else d


def main():
    runs = [a for a in sys.argv[1:] if not a.startswith("--")]
    rows = {}
    for r in runs:
        t = os.path.basename(r.rstrip("/"))
        m = json.load(open(os.path.join(r, "final", "metrics.json")))
        c = json.load(open(os.path.join(r, "resolved.json")))
        g = lambda k: m.get(k)
        row = {}
        for cor in C9:
            row[f"setup {cor}"] = round(g(f"timing__setup__ws__corner:{cor}"), 3)
        for cor in C9:
            row[f"hold {cor}"] = round(g(f"timing__hold__ws__corner:{cor}"), 3)
        for cor in C9:
            row[f"slew {cor}"] = g(f"design__max_slew_violation__count__corner:{cor}")
        for cor in C9:
            row[f"cap {cor}"] = g(f"design__max_cap_violation__count__corner:{cor}")
        row["setup vio count (all)"] = g("timing__setup_vio__count")
        row["hold vio count (all)"] = g("timing__hold_vio__count")
        row["antenna violations"] = g("route__antenna_violation__count")
        row["antenna diodes (diode_2 cells)"] = g("design__instance__count__class:antenna_cell")
        row["diodes inserted by repair (antenna_diodes_count)"] = g("antenna_diodes_count")
        row["magic / klayout DRC, LVS"] = f"{g('magic__drc_error__count')} / {g('klayout__drc_error__count')} / {g('design__lvs_error__count')}"
        row["die (um)"] = f"{c['DIE_AREA'][2]} x {c['DIE_AREA'][3]}"
        row["stdcell area post-layout (um2)"] = round(g("design__instance__area__stdcell"))
        row["utilisation post-layout"] = round(g("design__instance__utilization"), 3)
        row["timing repair buffers"] = g("design__instance__count__class:timing_repair_buffer")
        row["clock skew setup, max_ss (ns)"] = round(g("clock__skew__worst_setup__corner:max_ss_100C_1v60"), 3)
        tm = rd(f"logs/{t}.time")
        row["wall time (min)"] = round(int(tm) / 60) if tm.isdigit() else tm
        row["exit code"] = rd(f"logs/{t}.exit")
        rows[t] = row
    s = subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "summarize_array.py"),
                        "--logs", "logs"] + runs, capture_output=True, text=True).stdout.splitlines()
    hdr = s[0].split(",")
    for line in s[1:]:
        v = dict(zip(hdr, line.split(",")))
        rows[v["run"]]["signoff_clean (summarize_array.py)"] = v["signoff_clean"]
        rows[v["run"]]["fail_reasons"] = v["fail_reasons"]
    tags = list(rows)
    keys = list(rows[tags[0]])
    if "--md" in sys.argv:
        print("| item | " + " | ".join(tags) + " |"); print("| --- |" + " --- |" * len(tags))
        for k in keys: print(f"| {k} | " + " | ".join(str(rows[t].get(k)) for t in tags) + " |")
    else:
        print("item," + ",".join(tags))
        for k in keys: print(f"{k}," + ",".join(str(rows[t].get(k)).replace(",", ";") for t in tags))


if __name__ == "__main__":
    main()
