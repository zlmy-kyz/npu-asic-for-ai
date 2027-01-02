"""mutate.py : used by cdc/mutants.py and ncdc/mutants.py. Copies soc_v1/rtl, changes one thing, runs
the test on the copy. It has to fail (exit code 1, not a build error) and a BAD line has to match."""
import concurrent.futures, os, pathlib, re, shutil, subprocess, sys
RTL = pathlib.Path(__file__).resolve().parent.parent / 'rtl'
def make(out, name, edits):
    d = pathlib.Path(out) / f'm{name}'; shutil.rmtree(d, ignore_errors=True); shutil.copytree(RTL, d / 'rtl')
    for f, a, b in edits:
        p = d / 'rtl' / f; t = p.read_text(encoding='utf-8')
        if t.count(a) != 1: sys.exit(f'mutant {name}: text found {t.count(a)} times in {f}: {a}')
        p.write_text(t.replace(a, b), encoding='utf-8')
    return d
def run_all(out, script, size, table, env={}):
    pathlib.Path(out).mkdir(parents=True, exist_ok=True)
    def run(m):
        d = make(out, m[0], m[2])
        r = subprocess.run(['bash', str(script), str(d / 'out'), size], text=True, capture_output=True,
                           env=dict(os.environ, RTL=str(d / 'rtl'), NOLINT='1', SEEDS='1 2 3', **env))
        return r.returncode, r.stdout + r.stderr
    missed = 0
    with concurrent.futures.ThreadPoolExecutor(int(os.environ.get('JOBS', '3'))) as ex:
        first, *rest = ex.map(run, [('0', '', [], '')] + table)
        if first[0]: print('BAD  the modules without an error do not pass\n' + first[1]); sys.exit(1)
        print('ok   without an error: passes')
        for (name, what, _, want), (code, text) in zip(table, rest):
            lines = [l for l in text.splitlines() if l.startswith('BAD')]; hit = [l for l in lines if re.search(want, l)]
            if code == 1 and hit: print(f'ok   {name}: {what}: {len(lines)} of 4 runs, {hit[0][5:150]}')
            else: missed += 1; print(f'MISSED {name}: {what}: exit {code}, ' + ('; '.join(lines) or text[-300:]))
    return missed
def end(n, missed):
    print(f'{n - missed} of {n} caught'); sys.exit(missed != 0)
