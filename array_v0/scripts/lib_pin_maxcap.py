#!/usr/bin/env python3
"""Print max_capacitance of an output pin of a cell in liberty files.

Usage: lib_pin_maxcap.py CELL PIN LIB [LIB ...]
Reads .lib or .lib.gz, finds cell(CELL) -> pin(PIN), prints max_capacitance
and the library's capacitive_load_unit. Exits 1 if not found exactly once.
"""
import gzip, re, sys

def opener(p):
    return gzip.open(p, 'rt') if p.endswith('.gz') else open(p)

def find(lib, cell, pin):
    txt = opener(lib).read()
    unit = re.search(r'capacitive_load_unit\s*\(([^)]*)\)', txt)
    m = list(re.finditer(r'\bcell\s*\(\s*"?%s"?\s*\)' % re.escape(cell), txt))
    if len(m) != 1:
        return None, unit, len(m)
    # walk braces to get the cell body
    i = txt.index('{', m[0].end()); depth = 0; j = i
    while True:
        if txt[j] == '{': depth += 1
        elif txt[j] == '}':
            depth -= 1
            if depth == 0: break
        j += 1
    body = txt[i:j]
    pm = list(re.finditer(r'\bpin\s*\(\s*"?%s"?\s*\)' % re.escape(pin), body))
    if len(pm) != 1:
        return None, unit, -len(pm)
    k = body.index('{', pm[0].end()); depth = 0; e = k
    while True:
        if body[e] == '{': depth += 1
        elif body[e] == '}':
            depth -= 1
            if depth == 0: break
        e += 1
    pbody = body[k:e]
    caps = re.findall(r'^\s*max_capacitance\s*:\s*([0-9.eE+-]+)', pbody, re.M)
    return caps, unit, 1

cell, pin, libs = sys.argv[1], sys.argv[2], sys.argv[3:]
bad = 0
for lib in libs:
    caps, unit, n = find(lib, cell, pin)
    u = unit.group(1).strip() if unit else '?'
    if not caps or len(caps) != 1:
        print(f'{lib}: NOT FOUND exactly once (cell/pin matches {n}, caps {caps})'); bad = 1
    else:
        print(f'{lib.split("/")[-1]}  {cell}/{pin}  max_capacitance {caps[0]}  (capacitive_load_unit {u})')
sys.exit(bad)
