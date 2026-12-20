"""Summarise LibreLane full-flow runs for spec v1 tables.
Sign-off clean (spec v1 definition): setup and hold WNS >= 0 in every nom_* and
max_* corner, Magic DRC = KLayout DRC = LVS = 0, and LibreLane exit code 0
(logs/<tag>.exit). min_* corners and antenna are reported too.
usage: summarize_v1.py <run_dir>...  -> CSV on stdout"""
import json, os, re, sys, glob
C3 = ["tt_025C_1v80", "ss_100C_1v60", "ff_n40C_1v95"]
hdr = ["run", "period", "tt_setup", "nom_ss_setup", "max_ss_setup", "min_ss_setup", "nom_ff_hold",
       "worst_hold_all", "worst_setup_nommax", "worst_hold_nommax", "magic_drc", "klayout_drc", "lvs",
       "antenna_nets", "slew_vio_nom_ss", "slew_vio_max_ss", "exit", "signoff_clean",
       "synth_area_wrap", "synth_cells_wrap", "stdcell_area_pnr", "util", "strategy", "extrap_fmax_nom_ss_MHz", "extrap_fmax_max_ss_MHz"]
print(",".join(hdr))
for r in sys.argv[1:]:
    tag = os.path.basename(r.rstrip('/'))
    mf = os.path.join(r, 'final', 'metrics.json')
    if not os.path.exists(mf):
        print(tag + ",(no final metrics)"); continue
    m = json.load(open(mf)); c = json.load(open(os.path.join(r, 'resolved.json')))
    S = lambda cor: m[f"timing__setup__ws__corner:{cor}"]
    H = lambda cor: m[f"timing__hold__ws__corner:{cor}"]
    nm = [p + x for p in ("nom_", "max_") for x in C3]
    allc = nm + ["min_" + x for x in C3]
    ws = min(S(x) for x in nm); wh = min(H(x) for x in nm)
    ex = os.path.join(os.path.dirname(r.rstrip('/')), '..', 'logs', tag + '.exit')
    rc = open(ex).read().strip() if os.path.exists(ex) else '?'
    drc = (m.get('magic__drc_error__count'), m.get('klayout__drc_error__count'), m.get('design__lvs_error__count'))
    clean = ws >= 0 and wh >= 0 and all(d == 0 for d in drc) and rc == '0'
    st = glob.glob(os.path.join(r, '*-yosys-synthesis'))[0]
    rpt = open(os.path.join(st, 'reports', 'stat.rpt')).read()
    sa = float(re.search(r"Chip area for module .*?: ([\d.]+)", rpt).group(1))
    sc = int(re.search(r"^\s+(\d+)\s+\S+\s+cells$", rpt, re.M).group(1))
    P = float(c['CLOCK_PERIOD'])
    f = lambda w: round(1000.0 / (P - w), 1)
    row = [tag, P, S("nom_tt_025C_1v80"), S("nom_ss_100C_1v60"), S("max_ss_100C_1v60"), S("min_ss_100C_1v60"),
           H("nom_ff_n40C_1v95"), min(H(x) for x in allc), ws, wh, *drc,
           m.get('route__antenna_violation__count'),
           m.get('design__max_slew_violation__count__corner:nom_ss_100C_1v60'),
           m.get('design__max_slew_violation__count__corner:max_ss_100C_1v60'),
           rc, 'YES' if clean else 'no', sa, sc, m['design__instance__area__stdcell'],
           round(m['design__instance__utilization'], 3), c['SYNTH_STRATEGY'],
           f(S("nom_ss_100C_1v60")), f(S("max_ss_100C_1v60"))]
    print(",".join(str(round(x, 3)) if isinstance(x, float) else str(x) for x in row))
