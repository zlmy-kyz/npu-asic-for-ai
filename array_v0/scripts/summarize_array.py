"""Summarise LibreLane full-flow runs and judge sign-off.

Sign-off clean (array spec v0.1, same definition as RESULTS_v1.md section 10):
  - setup and hold WNS >= 0 in every nom_* and max_* corner
  - Magic DRC = KLayout DRC = LVS = 0
  - LibreLane exit code 0 (<logs>/<tag>.exit); a missing .exit file fails
    (exit_missing)
  - max slew violations = 0 and max cap violations = 0 in all 9 corners
    (min / nom / max parasitics x tt / ss / ff)
  - spec v0.7: max cap is judged against each pin's liberty max_capacitance.
    The run must have SIGNOFF_SDC_FILE = .../signoff_v07.sdc (base.sdc minus
    set_max_capacitance, scripts/make_signoff_sdc.py); then the metrics' cap
    counts are against the liberty limits (cap_limit = lib). Older runs have
    the 0.2 pF SDC limit (cap_limit = 0.2pF); OpenSTA uses min(SDC, liberty),
    so a 0 there also means 0 against the liberty limits.
  - cap above 0.2 pF is record-only: cap02_vio_<corner> columns come from
    cap02.json next to the run / report (written by flow/sta_signoff_check.py
    mode cap02); for older runs they equal the cap counts; '?' if unknown.
  - antenna violations = 0 (route__antenna_violation__count, the antenna_nets
    column)
A missing count (slew, cap or antenna) is a failure, never read as zero.
Max fanout violations are reported per corner but are not part of the
verdict (open item). signoff_clean_old is the earlier definition without
slew, cap and antenna, kept only for comparison.

Each argument is either a LibreLane run directory (final/metrics.json,
resolved.json, NN-yosys-synthesis/reports/stat.rpt) or a packaged report
directory (metrics.json, resolved.json, synth_stat.rpt), e.g. array_v0/reports/<run>.
The tag is the directory name. Copied from v1/scripts/summarize_v1.py (main
c3c380c); only the two synth column names changed.

usage: summarize_array.py [--logs DIR] <run_or_report_dir>...  -> CSV on stdout
  --logs DIR  where <tag>.exit files live; default: <dir>/../../logs for run
              directories, <dir>/../../flow/logs for report directories
"""
import argparse, glob, json, os, re, sys

C3 = ["tt_025C_1v80", "ss_100C_1v60", "ff_n40C_1v95"]
NOM_MAX = [p + x for p in ("nom_", "max_") for x in C3]
ALL9 = [p + x for p in ("min_", "nom_", "max_") for x in C3]
DRV = [("slew", "design__max_slew_violation__count"),
       ("cap", "design__max_cap_violation__count"),
       ("fanout", "design__max_fanout_violation__count")]

hdr = ["run", "period", "tt_setup", "nom_ss_setup", "max_ss_setup", "min_ss_setup", "nom_ff_hold",
       "worst_hold_all", "worst_setup_nommax", "worst_hold_nommax", "magic_drc", "klayout_drc", "lvs",
       "antenna_nets", "slew_vio_nom_ss", "slew_vio_max_ss", "exit", "signoff_clean",
       "synth_area", "synth_cells", "stdcell_area_pnr", "util", "strategy",
       "extrap_fmax_nom_ss_MHz", "extrap_fmax_max_ss_MHz",
       "signoff_clean_old", "slew_vio_worst", "cap_vio_worst", "fanout_vio_worst", "fail_reasons",
       "cap_limit", "cap02_vio_worst"]
hdr += [f"{n}_vio_{c}" for n, _ in DRV for c in ALL9]
hdr += [f"cap02_vio_{c}" for c in ALL9]


def locate(r):
    """Return (metrics, resolved, stat.rpt, default exit dir) for either layout."""
    if os.path.exists(os.path.join(r, 'final', 'metrics.json')):
        st = glob.glob(os.path.join(r, '*-yosys-synthesis', 'reports', 'stat.rpt'))
        return (os.path.join(r, 'final', 'metrics.json'), os.path.join(r, 'resolved.json'),
                st[0] if st else None, os.path.join(r, '..', '..', 'logs'))
    if os.path.exists(os.path.join(r, 'metrics.json')):
        st = os.path.join(r, 'synth_stat.rpt')
        return (os.path.join(r, 'metrics.json'), os.path.join(r, 'resolved.json'),
                st if os.path.exists(st) else None, os.path.join(r, '..', '..', 'flow', 'logs'))
    return None


def fmt(x):
    return str(round(x, 3)) if isinstance(x, float) else str(x)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--logs')
    ap.add_argument('dirs', nargs='+')
    a = ap.parse_args()
    print(",".join(hdr))
    for r in a.dirs:
        tag = os.path.basename(r.rstrip('/'))
        loc = locate(r)
        if loc is None:
            print(tag + ",(no metrics)"); continue
        mf, cf, sf, logs = loc
        m = json.load(open(mf)); c = json.load(open(cf))
        so = c.get('SIGNOFF_SDC_FILE') or ''
        cap_limit = 'lib' if os.path.basename(str(so)) == 'signoff_v07.sdc' else '0.2pF'
        c02f = os.path.join(r, 'cap02.json')
        S = lambda cor: m[f"timing__setup__ws__corner:{cor}"]
        H = lambda cor: m[f"timing__hold__ws__corner:{cor}"]
        ws = min(S(x) for x in NOM_MAX); wh = min(H(x) for x in NOM_MAX)
        ex = os.path.join(a.logs or logs, tag + '.exit')
        rc = open(ex).read().strip() if os.path.exists(ex) else '?'
        drc = (m.get('magic__drc_error__count'), m.get('klayout__drc_error__count'),
               m.get('design__lvs_error__count'))
        # A missing per-corner count is treated as a failure, never as zero.
        per = {n: [m.get(f"{k}__corner:{cor}") for cor in ALL9] for n, k in DRV}
        worst = {n: (None if None in v else max(v)) for n, v in per.items()}

        reasons = []
        if ws < 0: reasons.append('setup')
        if wh < 0: reasons.append('hold')
        if not all(d == 0 for d in drc): reasons.append('drc_lvs')
        if rc == '?': reasons.append('exit_missing')   # no <tag>.exit file: fail
        elif rc != '0': reasons.append('exit')
        clean_old = not reasons
        for n in ('slew', 'cap'):
            if worst[n] is None: reasons.append(n + '_missing')
            elif worst[n] > 0: reasons.append(n)
        ant = m.get('route__antenna_violation__count')
        if ant is None: reasons.append('antenna_missing')
        elif ant > 0: reasons.append('antenna')
        clean = not reasons

        sa = sc = ''
        if sf:
            rpt = open(sf).read()
            mm = re.search(r"Chip area for module .*?: ([\d.]+)", rpt)
            mc = re.search(r"^\s+(\d+)\s+\S+\s+cells$", rpt, re.M)
            sa = float(mm.group(1)) if mm else ''
            sc = int(mc.group(1)) if mc else ''
        P = float(c['CLOCK_PERIOD'])
        f = lambda w: round(1000.0 / (P - w), 1)
        row = [tag, P, S("nom_tt_025C_1v80"), S("nom_ss_100C_1v60"), S("max_ss_100C_1v60"),
               S("min_ss_100C_1v60"), H("nom_ff_n40C_1v95"), min(H(x) for x in ALL9), ws, wh, *drc,
               m.get('route__antenna_violation__count'),
               m.get('design__max_slew_violation__count__corner:nom_ss_100C_1v60'),
               m.get('design__max_slew_violation__count__corner:max_ss_100C_1v60'),
               rc, 'YES' if clean else 'no', sa, sc, m['design__instance__area__stdcell'],
               round(m['design__instance__utilization'], 3), c['SYNTH_STRATEGY'],
               f(S("nom_ss_100C_1v60")), f(S("max_ss_100C_1v60")),
               'YES' if clean_old else 'no', worst['slew'], worst['cap'], worst['fanout'],
               '+'.join(reasons) or '-']
        if os.path.exists(c02f):
            c02 = json.load(open(c02f)); cap02 = [c02.get(cor, '?') for cor in ALL9]
        elif cap_limit == '0.2pF':
            cap02 = per['cap']
        else:
            cap02 = ['?'] * 9
        row += [cap_limit, '?' if '?' in cap02 or None in cap02 else max(cap02)]
        row += [v for n, _ in DRV for v in per[n]]
        row += cap02
        print(",".join(fmt(x) for x in row))


if __name__ == '__main__':
    sys.exit(main())
