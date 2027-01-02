#!/usr/bin/env python3
"""check_stages.py RTL : every synchroniser has 3 stages. No simulation with the random synchroniser
and no report of Vivado shows a missing stage, so the source is looked at: the default of cdc_sync is
3, nobody gives STAGES another value, and ASYNC_REG is on the registers."""
import pathlib, re, sys
bad, used, resets = [], 0, 0
for p in sorted(pathlib.Path(sys.argv[1]).glob('*.sv')):
    t = re.sub(r'//.*|/\*.*?\*/', '', p.read_text(encoding='utf-8'))
    if p.name == 'cdc_sync.sv':
        if not re.search(r'parameter\s+int\s+STAGES\s*=\s*3\b', t): bad.append('cdc_sync.sv: the default of STAGES is not 3')
        if not re.search(r'\(\*\s*ASYNC_REG\s*=\s*"TRUE"\s*\*\)\s*logic\s*\[STAGES-1:0\]', t): bad.append('cdc_sync.sv: ASYNC_REG is missing')
    elif p.name == 'cdc_rst.sv':
        if not re.search(r'\(\*\s*ASYNC_REG\s*=\s*"TRUE"\s*\*\)\s*logic s0, s1, s2;', t): bad.append('cdc_rst.sv: ASYNC_REG is missing')
        if not all(x in t for x in ("s0 <= 1'b1;", 's1 <= s0;', 's2 <= s1;', 'assign up = s2;')): bad.append('cdc_rst.sv: not 3 stages')
    else:
        resets += len(re.findall(r'\bcdc_rst\b', t))
        if re.search(r'\bSTAGES\b', t): bad.append(f'{p.name}: sets STAGES')
        used += len(re.findall(r'\bcdc_sync\b', t))
if bad: print('\n'.join('BAD  ' + b for b in bad)); sys.exit(1)
if not used: print('BAD  no cdc_sync found'); sys.exit(1)
print(f'ok   {used} synchronisers and {resets} for a reset, all with 3 stages')
