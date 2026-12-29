#!/usr/bin/env python3
"""Make the v1 SDC (used for both P&R and sign-off) from LibreLane's base.sdc.

usage: make_sdc_v1.py BASE_SDC OUT_SDC

Only two changes, each checked:
 1. the set_max_capacitance block is removed, so max cap is judged against
    the liberty limit of every output pin;
 2. after the set_max_transition block one line is added that gives the clock
    network its own, tighter limit (spec v1: data 1.0 ns, clock 0.60 ns).
The data limit itself comes from MAX_TRANSITION_CONSTRAINT = 1.0.
"""
import hashlib, sys

CAP = ['if { [info exists ::env(MAX_CAPACITANCE_CONSTRAINT)] } {',
       'set_max_capacitance $::env(MAX_CAPACITANCE_CONSTRAINT) [current_design]', '}']
CLK = 'set clocks [get_clocks $clock_name]'
NEW = ['# spec v1: clock network limit 0.60 ns (data: MAX_TRANSITION_CONSTRAINT)',
       'set_max_transition 0.60 -clock_path $clocks']

src, out = sys.argv[1:3]
raw = open(src, 'rb').read()
ls = raw.decode().split('\n')
st = [l.strip() for l in ls]
hit = [i for i in range(len(st) - 2) if st[i:i + 3] == CAP]
assert len(hit) == 1, f'set_max_capacitance block found {len(hit)} times'
ls = ls[:hit[0]] + ls[hit[0] + 3:]
st = [l.strip() for l in ls]
assert st.count(CLK) == 1, 'clock line not found exactly once'
k = st.index(CLK) + 1
ls = ls[:k] + NEW + ls[k:]
txt = '\n'.join(ls)
assert 'set_max_capacitance' not in txt and txt.count('-clock_path') == 1
assert not any(w in txt for w in ('set_false_path', 'set_multicycle_path'))
hdr = [f'# {src} sha256 {hashlib.sha256(raw).hexdigest()}', '# changed by array_v1/scripts/make_sdc_v1.py']
open(out, 'w').write('\n'.join(hdr + ls))
print('OK', out)
