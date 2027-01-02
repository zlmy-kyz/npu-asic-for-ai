#!/usr/bin/env python3
"""netcmp.py GOOD NEW : is the logic of two netlists the same? Both from netdump.tcl, GOOD after the
synthesis (or opt_design), NEW after placement or routing. Placement and phys_opt_design take logic apart and
put it together again; no timing report notices when that goes wrong, and it did (ISSUES_soc_v1.md).
Registers, RAM and DSP are matched by name, copies (_replica, _rep) to the one they were made from. What is in
front of every input of them is computed with the same random values in both, 64 x ROUNDS patterns. This is not
a proof, but a difference that shows in one pattern of a thousand is found for sure. Exit code 0: no difference."""
import collections, random, re, sys
ROUNDS = 64; M = (1 << 64) - 1
COMB = re.compile(r'^(LUT[1-6]|MUXF[78]|CARRY4|BUFG|IBUF|OBUF|INV|BUF)$')

class Net:
    def __init__(s, path):
        s.type, s.init, s.drv, s.inv, s.att = {}, {}, {}, set(), {}
        for l in open(path, encoding='utf-8'):
            f = l.rstrip('\n').split('\t')
            if f[0] == 'C': s.type[f[1]] = f[2]; s.init[f[1]] = f[3]
            elif f[0] == 'N':
                for p in f[2:]: s.drv[p] = f[1]
            elif f[0] == 'I': s.inv.add(f[1])
            elif f[0] == 'A': s.att[(f[1], f[2])] = f[3]
        s.table = {}
        for c, t in s.type.items():
            if t.startswith('LUT'): s.table[c] = int(s.init[c].split("'h")[1], 16)
    def run(s, source):                                         # value of every pin that drives something
        val, sys.setrecursionlimit = {}, sys.setrecursionlimit
        def get(pin):
            d = s.drv.get(pin)
            return 0 if d is None else out(d)
        def out(d):
            stack = [d]
            while stack:
                x = stack[-1]
                if x in val: stack.pop(); continue
                c, p = x.rsplit('/', 1) if '/' in x else (x, ''); t = s.type.get(c, '')
                if x.startswith('PORT:') or not t: val[x] = source(x); stack.pop(); continue
                if t == 'VCC': val[x] = M; stack.pop(); continue
                if t == 'GND': val[x] = 0; stack.pop(); continue
                if not COMB.match(t): val[x] = source(x); stack.pop(); continue
                if t.startswith('LUT'): ins = [f'{c}/I{i}' for i in range(int(t[3]))]
                elif t.startswith('MUXF'): ins = [c + '/I0', c + '/I1', c + '/S']
                elif t == 'CARRY4':
                    k = int(p[-2]); ins = [c + '/CI', c + '/CYINIT'] + [f'{c}/S[{i}]' for i in range(k + 1)] + [f'{c}/DI[{i}]' for i in range(k + 1)]
                else: ins = [c + '/I']
                need = [s.drv[i] for i in ins if i in s.drv and s.drv[i] not in val]
                if need: stack.extend(need); continue
                v = [val[s.drv[i]] if i in s.drv else 0 for i in ins]
                if t.startswith('LUT'):
                    tab, r = s.table[c], 0
                    for m in range(1 << len(v)):
                        if tab >> m & 1:
                            a = M
                            for i, w in enumerate(v): a &= w if m >> i & 1 else ~w
                            r |= a
                    r &= M
                elif t.startswith('MUXF'): r = (v[1] & v[2] | v[0] & ~v[2]) & M
                elif t == 'CARRY4':
                    cy = v[0] | v[1]; S, D = v[2:3 + k], v[3 + k:]
                    for i in range(k + 1): o = S[i] ^ cy; cy = (S[i] & cy | ~S[i] & D[i]) & M
                    r = o if p.startswith('O[') else cy
                else: r = ~v[0] & M if t == 'INV' else v[0]
                val[x] = r; stack.pop()
            return val[d]
        return get

SUF = re.compile(r'(_replica(_\d+)?|_rep(__\d+)?|_rewire|_lopt(_replica)?(_\d+)?)$')
def main():
    a, b = Net(sys.argv[1]), Net(sys.argv[2])
    def base(c):                                                # the cell in GOOD from which this one was made
        while c not in a.type:
            d = SUF.sub('', c)
            if d == c: return None
            c = d
        return c
    seq = [c for c, t in b.type.items() if not COMB.match(t) and t not in ('VCC', 'GND')]
    bas = {c: base(c) for c in seq}
    # registers of a DSP input that were moved out of the DSP (X_psdsp): AREG or BREG went from 1 to 0 and every
    # pin of that input comes from such a register. Then D stands for the pin of the DSP, CE and R for CEx2 and RSTx
    moved, out, wrong = {}, set(), []
    for c in [c for c in seq if b.type[c] == 'DSP48E1' and bas[c]]:
        for x in 'AB':
            if a.att.get((bas[c], x + 'REG')) == b.att.get((c, x + 'REG')): continue
            ps = [p for p in b.drv if p.startswith(f'{c}/{x}[')]
            for p in ps:
                d = b.drv[p].rsplit('/', 1)[0]
                if (a.att[(bas[c], x + 'REG')], b.att[(c, x + 'REG')]) == ('1', '0') and d.endswith('_psdsp') and b.type[d] == 'FDRE':
                    moved[p] = (d + '/D', p.replace(c, bas[c], 1)); out.add(d)
                    moved[d + '/CE'] = (d + '/CE', f'{bas[c]}/CE{x}2'); moved[d + '/R'] = (d + '/R', f'{bas[c]}/RST{x}')
                elif b.type.get(d) not in ('VCC', 'GND'): wrong.append(p)
        for r in ('CREG', 'DREG', 'ADREG', 'MREG', 'PREG'):
            if a.att.get((bas[c], r)) != b.att.get((c, r)): wrong.append(f'{c} {r}')
    lost = [c for c in seq if bas[c] is None and c not in out]
    pins = collections.defaultdict(list)
    for p in b.drv:
        c, q = p.rsplit('/', 1)
        if c in bas and bas[c]: pins[c].append(q)
    diff, seen, n = collections.Counter(), {}, 0
    for r in range(ROUNDS):
        memo = {}
        def src(x, m=memo, r=r):
            c, p = x.rsplit('/', 1) if '/' in x else (x, ''); k = f'{bas.get(c) or c}/{p}'
            if k not in m: m[k] = random.Random(f'{r} {k}').getrandbits(64) if r % 4 else (random.Random(f'{r} {k}').getrandbits(64) & random.Random(f'{r} {k} b').getrandbits(64) & random.Random(f'{r} {k} c').getrandbits(64))
            return m[k]
        ga, gb = a.run(src), b.run(src)
        for p, (new, old) in moved.items():
            x = ga(old) ^ gb(new); n += 1
            if x: diff[tuple(p.rsplit('/', 1))] += bin(x).count('1')
        for c, qs in pins.items():
            for q in qs:
                if q in ('C', 'CLK', 'CLKARDCLK', 'CLKBWRCLK') or f'{c}/{q}' in moved: continue
                pa = f'{bas[c]}/{q}'
                if pa not in a.drv: seen[(c, q)] = 'input is open in GOOD'; continue
                n += 1; x = ga(pa) ^ gb(f'{c}/{q}')
                if x: diff[(c, q)] += bin(x).count('1')
    print(f'{len(seq)} registers, RAMs and DSPs, {len(lost)} without a counterpart, {n // ROUNDS} inputs compared with {64 * ROUNDS} patterns')
    if out: print(f'{len(out)} registers were moved out of DSPs, compared with the inputs of the DSPs')
    for c in lost[:10]: print('  no counterpart:', c, b.type[c])
    for w in wrong[:10]: print('  DSP registers changed in another way:', w)
    for (c, q), w in list(seen.items())[:10]: print('  ', c, q, w)
    for (c, q), k in sorted(diff.items(), key=lambda t: -t[1])[:60]: print(f'DIFFERENT {c}/{q}: {k} of {64 * ROUNDS} patterns')
    inv = a.inv ^ b.inv
    if inv: print('inverted pins differ:', sorted(inv)[:10])
    bad = len(diff) + len(lost) + len(inv) + len(wrong); print('the same logic' if not bad else f'NOT THE SAME: {len(diff)} inputs'); return bad != 0
sys.exit(main())
