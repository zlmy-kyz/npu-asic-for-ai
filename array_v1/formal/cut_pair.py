#!/usr/bin/env python3
"""Pair and cut the flip-flops of two flattened Yosys JSON netlists (cut_lec.sh).

usage: cut_pair.py GOLD.json GATE.json GOLD_CUT.json GATE_CUT.json [PAIRS.json]
(PAIRS.json: gate flip-flop cell -> all names of the pair, for path_classes)

A flip-flop bit is named by every public name of its Q net (bit-level, e.g.
"acc[5]", "a_q[3]", "a_l[8]": a net can have several names). A gold bit and a
gate bit are a pair when they share a name. Every flip-flop bit of both sides
must end up in exactly one pair, else this exits 1 and lists the problems.
A flip-flop bit that is in no pair is accepted only if it can never reach a
primary output (computed bit by bit through flip-flops, cell by cell, and so
conservatively, through all other cells); such bits are dropped and counted.
This covers the unused words that memory mapping adds to the RTL's delay
lines when their depth is not a power of two. Each pair p becomes, on both sides, an input port "q|<name>" driving the Q net
and an output port "d|<name>" on the D net; the flip-flop cell is removed.

v1 (array_v0 ISSUES 63): cutting a flip-flop drops its clock pin, so a wrong
clock would go unseen. Before the cut the clock pin of EVERY flip-flop of both
sides is traced back, through buffers and inverters only, and must reach the
input port "clk" without inversion; anything else is a problem and exits 1.
"""
import json, sys

CLK_PORT = 'clk'
FF = {'$dff': ('CLK', 'D', 'Q'), '$_DFF_P_': ('C', 'D', 'Q')}

def load(path):
    d = json.load(open(path))
    mods = d['modules']
    top = [m for m in mods if m == 'pe_array'] or list(mods)
    return d, mods[top[0]]

def bit_names(mod):
    names = {}
    for n, w in mod['netnames'].items():
        if w.get('hide_name') or n.startswith('$'):
            continue
        bits = w['bits']; off = w.get('offset', 0)
        for i, b in enumerate(bits):
            if isinstance(b, str):
                continue
            nm = n if len(bits) == 1 else f'{n}[{off + i}]'
            names.setdefault(b, set()).add(nm)
    return names

def flops(mod, side, problems):
    out = []   # (cell, index, dbit, qbit)
    for cn, c in mod['cells'].items():
        t = c['type']
        if t in FF:
            _, dp, qp = FF[t]
            ds, qs = c['connections'][dp], c['connections'][qp]
            for i, (db, qb) in enumerate(zip(ds, qs)):
                out.append((cn, i, db, qb))
        elif 'dff' in t.lower() or 'dlatch' in t.lower() or t.startswith('$_SDFF') or t.startswith('$_DFFE'):
            problems.append(f'{side}: unsupported flip-flop cell {cn} type {t}')
    return out

def clock_problems(mod, side):
    """Trace every flip-flop clock pin to the clk port (see the module docstring)."""
    clk = mod['ports'][CLK_PORT]['bits'][0]
    drv = {}
    for cn, c in mod['cells'].items():
        for p, bits in c['connections'].items():
            if c.get('port_directions', {}).get(p) == 'output':
                for i, b in enumerate(bits): drv.setdefault(b, []).append((cn, i))
    bad = []; n = 0; through = 0
    for cn, c in mod['cells'].items():
        if c['type'] not in FF: continue
        n += 1
        cp = FF[c['type']][0]
        inv = False
        if c['type'] == '$dff' and int(str(c['parameters']['CLK_POLARITY']), 2) != 1: inv = True
        b = c['connections'][cp][0]; why = None; hops = 0
        while b != clk:
            d = drv.get(b, [])
            if isinstance(b, str) or len(d) != 1: why = f'clock net {b} has {len(d)} drivers and is not {CLK_PORT}'; break
            k, i = d[0]; t = mod['cells'][k]['type']
            if t in ('$not', '$_NOT_'): inv = not inv
            elif t not in ('$buf', '$_BUF_', '$pos'): why = f'clock comes through {k} type {t}'; break
            b = mod['cells'][k]['connections']['A'][i]; hops += 1
            if hops > 1000: why = 'clock loop'; break
        through = max(through, hops)
        if why is None and inv: why = 'clock is inverted'
        if why: bad.append(f'{side}: flip-flop {cn}: {why}')
    print(f'{side}: clock pins checked {n}, not fed by {CLK_PORT} or inverted {len(bad)}')
    return bad

def observable(mod):
    """Bits that can reach a primary output: backward closure from the output
    ports. Flip-flops go bit by bit (D[i] -> Q[i]); any other cell is taken
    as a whole (every input may reach every output), which only adds bits."""
    drv = {}   # bit -> list of (cell, kind, index)
    for cn, c in mod['cells'].items():
        dirs = c.get('port_directions', {})
        if c['type'] in FF:
            _, dp, qp = FF[c['type']]
            for i, b in enumerate(c['connections'][qp]):
                drv.setdefault(b, []).append(('ff', cn, i))
        else:
            for p, bits in c['connections'].items():
                if dirs.get(p) == 'output':
                    for b in bits:
                        drv.setdefault(b, []).append(('cell', cn, None))
    seen = set(); stack = []
    for p in mod['ports'].values():
        if p['direction'] == 'output':
            stack += [b for b in p['bits'] if not isinstance(b, str)]
    done_cells = set()
    while stack:
        b = stack.pop()
        if b in seen:
            continue
        seen.add(b)
        for kind, cn, i in drv.get(b, ()):
            c = mod['cells'][cn]
            if kind == 'ff':
                d = c['connections'][FF[c['type']][1]][i]
                if not isinstance(d, str):
                    stack.append(d)
            elif cn not in done_cells:
                done_cells.add(cn)
                dirs = c.get('port_directions', {})
                for p, bits in c['connections'].items():
                    if dirs.get(p) == 'input':
                        stack += [x for x in bits if not isinstance(x, str)]
    return seen

def main():
    gold_d, gold = load(sys.argv[1]); gate_d, gate = load(sys.argv[2])
    problems = []
    gf = flops(gold, 'gold', problems); tf = flops(gate, 'gate', problems)
    problems += clock_problems(gold, 'gold') + clock_problems(gate, 'gate')
    gn = bit_names(gold); tn = bit_names(gate)
    obs = {'gold': observable(gold), 'gate': observable(gate)}
    dropped = {'gold': [], 'gate': []}
    print(f'flip-flop bits: gold {len(gf)}, gate {len(tf)}')
    by_name = {}
    for k, f in enumerate(tf):
        if isinstance(f[3], str):
            problems.append(f'gate: constant Q on {f[0]}'); continue
        for nm in tn.get(f[3], ()):
            by_name.setdefault(nm, set()).add(k)
    pairs, used = [], {}
    for g in gf:
        if isinstance(g[3], str):
            problems.append(f'gold: constant Q on {g[0]}'); continue
        names = gn.get(g[3], set())
        cand = set()
        for nm in names:
            cand |= by_name.get(nm, set())
        if len(cand) == 0 and g[3] not in obs['gold']:
            dropped['gold'].append(g); continue
        if len(cand) != 1:
            problems.append(f'gold flip-flop with names {sorted(names)[:4]}: {len(cand)} gate candidates')
            continue
        k = cand.pop()
        if k in used:
            problems.append(f'gate flip-flop {tf[k][0]} paired twice ({sorted(names)[:2]})'); continue
        shared = sorted(names & tn.get(tf[k][3], set()))
        used[k] = shared[0]
        pairs.append((g, tf[k], shared[0]))
    for k, f in enumerate(tf):
        if k not in used and not isinstance(f[3], str) and f[3] not in obs['gate']:
            dropped['gate'].append(f); continue
        if k not in used and not isinstance(f[3], str):
            problems.append(f'gate flip-flop {f[0]} (names {sorted(tn.get(f[3], set()))[:3]}) not paired')
    global PAIRS, GN, TN
    PAIRS, GN, TN = pairs, gn, tn
    print(f'pairs: {len(pairs)}')
    if len(sys.argv) > 5:
        json.dump({p[1][0]: sorted(gn.get(p[0][3], set()) | tn.get(p[1][3], set())) for p in pairs}, open(sys.argv[5], 'w'), indent=0)
    for side in ('gold', 'gate'):
        ex = sorted(sorted(gn.get(f[3], set()) if side == 'gold' else tn.get(f[3], set()))[:1][0] if (gn.get(f[3]) if side == 'gold' else tn.get(f[3])) else f[0] for f in dropped[side])
        print(f'{side}: {len(dropped[side])} flip-flop bits never reach an output and are dropped' + (f', e.g. {ex[:3]}' if ex else ''))
    if problems:
        print(f'{len(problems)} problems:'); [print('  ' + p) for p in problems[:50]]
        sys.exit(1)
    for mod, d, out, idx in ((gold, gold_d, sys.argv[3], 0), (gate, gate_d, sys.argv[4], 1)):
        cut_cells = set()
        for f in dropped['gold' if idx == 0 else 'gate']:
            cut_cells.add(f[0])
        for p in pairs:
            cell, i, db, qb = p[idx]
            cut_cells.add(cell)
            mod['ports'][f'q|{p[2]}'] = {'direction': 'input', 'bits': [qb]}
            mod['ports'][f'd|{p[2]}'] = {'direction': 'output', 'bits': [db]}
        for c in cut_cells:
            del mod['cells'][c]
        json.dump(d, open(out, 'w'))
    gnames = set(p[2] for p in pairs)
    print(f'cut: {len(pairs)} flip-flop bits on each side, {len(gnames)} distinct pair names')
    print('OK')

if __name__ == '__main__':
    main()
