#!/usr/bin/env python3
"""v0.7 pre-run check c: rerun LibreLane's STAPostPNR step on a finished run.

Usage (inside the container, from array_v0/flow):
  python3 sta_signoff_check.py RUN_DIR OUT_DIR          (check mode, below)
  python3 sta_signoff_check.py RUN_DIR OUT_DIR cap02    (record-only count)
cap02 mode: reruns the step once with SIGNOFF_SDC_FILE unset, i.e. with the
PnR SDC and its 0.2 pF set_max_capacitance, and writes RUN_DIR/cap02.json
{corner: max cap violation count above 0.2 pF}.
Runs three copies of the run's own STAPostPNR step (same config, same state_in):
  orig    : unchanged (should reproduce the run's metrics)
  signoff : SIGNOFF_SDC_FILE = signoff_v07.sdc
  neg     : signoff_v07.sdc + set_load 1.2 pF on clknet_2_0_0_clk (counter-example)
Then prints per-corner setup/hold ws, slew and cap violation counts for each.
"""
import glob, json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

run, out = sys.argv[1], sys.argv[2]
# use the same OpenROAD/OpenSTA build as the LibreLane flow (the plain `sta`
# on PATH in this image is a different build without define_corners)
os.environ["PATH"] = "/foss/tools/openroad-librelane/bin:" + os.environ["PATH"]
here = os.path.abspath(os.path.dirname(__file__))
sdir = glob.glob(os.path.join(run, '*-openroad-stapostpnr'))
assert len(sdir) == 1, sdir
sdir = sdir[0]
cfg = json.load(open(os.path.join(sdir, 'config.json')))
os.makedirs(out, exist_ok=True)
signoff = os.path.join(here, 'signoff_v07.sdc')
neg = os.path.join(out, 'signoff_v07_neg.sdc')
open(neg, 'w').write(open(signoff).read() +
    '\n# counter-example: extra 1.2 pF on a clkbuf_16 output net\n'
    'set_load 1.2 [get_nets clknet_2_0_0_clk]\n')
variants = {'orig': None, 'signoff': signoff, 'neg': neg}
mode = sys.argv[3] if len(sys.argv) > 3 else 'check'
if mode == 'cap02':
    variants = {'cap02': None}

def go(name):
    c = dict(cfg); c['SIGNOFF_SDC_FILE'] = variants[name]
    cf = os.path.join(out, f'config_{name}.json'); json.dump(c, open(cf, 'w'), indent=1)
    od = os.path.join(out, name)
    with open(os.path.join(out, f'{name}.log'), 'w') as lg:
        rc = subprocess.call(['python3', '-m', 'librelane.steps', 'run', '-c', cf,
                              '-i', os.path.join(sdir, 'state_in.json'), '-o', od,
                              '--hide-progress-bar'], stdout=lg, stderr=subprocess.STDOUT)
    return name, rc

with ThreadPoolExecutor(3) as ex:
    rcs = dict(ex.map(go, variants))
print('exit codes', rcs)
if mode == 'cap02':
    m = json.load(open(os.path.join(out, 'cap02', 'state_out.json')))['metrics']
    c02 = {c: m['design__max_cap_violation__count__corner:' + c] for c in cfg['STA_CORNERS']}
    json.dump(c02, open(os.path.join(run, 'cap02.json'), 'w'), indent=1)
    print('cap02', c02)
    sys.exit(0 if all(v == 0 for v in rcs.values()) else 1)

keys = [('setup ws', 'timing__setup__ws__corner:'), ('hold ws', 'timing__hold__ws__corner:'),
        ('slew', 'design__max_slew_violation__count__corner:'),
        ('cap', 'design__max_cap_violation__count__corner:')]
orig_m = json.load(open(os.path.join(run, 'final', 'metrics.json')))
res = {'run_final': orig_m}
for n in variants:
    so = os.path.join(out, n, 'state_out.json')
    res[n] = json.load(open(so))['metrics'] if os.path.exists(so) else {}
corners = cfg['STA_CORNERS']
rows = []
for k, p in keys:
    for c in corners:
        rows.append([k, c] + [res[n].get(p + c) for n in ['run_final'] + list(variants)])
w = ['item', 'corner', 'run_final'] + list(variants)
print('\t'.join(w))
for r in rows:
    print('\t'.join(f'{x:.4f}' if isinstance(x, float) else str(x) for x in r))
json.dump(rows, open(os.path.join(out, 'summary.json'), 'w'), indent=1)
