"""Summarise sky130 SRAM macro .lib files: area, operating conditions, clk->dout
delay (min/max over the NLDM table), setup/hold on addr/din, min clock period.
usage: python3 sram_lib.py <lib.gz>... ; also prints LEF SIZE if lef dir given via LEFDIR env"""
import gzip, re, sys, os

def tables(block, kind):
    out = []
    for m in re.finditer(kind + r'\s*\(\s*\w*\s*\)\s*\{(.*?)\}', block, re.S):
        vals = re.search(r'values\s*\((.*?)\)\s*;', m.group(1), re.S)
        if vals:
            nums = [float(x) for x in re.findall(r'-?[\d.]+(?:[eE][-+]?\d+)?', vals.group(1))]
            out += nums
    return out

def pin_blocks(txt):
    # crude brace matcher: yield (pin/bus name, body)
    for m in re.finditer(r'\b(pin|bus)\s*\(\s*([\w\[\]:]+)\s*\)\s*\{', txt):
        i = m.end(); d = 1
        while d and i < len(txt):
            if txt[i] == '{': d += 1
            elif txt[i] == '}': d -= 1
            i += 1
        yield m.group(2), txt[m.end():i - 1]

def timing_blocks(body):
    for m in re.finditer(r'\btiming\s*\(\s*\)\s*\{', body):
        i = m.end(); d = 1
        while d and i < len(body):
            if body[i] == '{': d += 1
            elif body[i] == '}': d -= 1
            i += 1
        yield body[m.end():i - 1]

for f in sys.argv[1:]:
    txt = gzip.open(f, 'rt').read()
    cell = re.search(r'cell\s*\(\s*(\w+)\s*\)', txt).group(1)
    area = float(re.search(r'area\s*:\s*([\d.]+)', txt).group(1))
    oc = re.search(r'operating_conditions\s*\(\s*\w+\s*\)\s*\{(.*?)\}', txt, re.S).group(1)
    proc = re.search(r'process\s*:\s*([\w.]+)', oc); volt = re.search(r'voltage\s*:\s*([\d.]+)', oc); temp = re.search(r'temperature\s*:\s*(-?[\d.]+)', oc)
    res = {}
    for name, body in pin_blocks(txt):
        for tb in timing_blocks(body):
            rp = re.search(r'related_pin\s*:\s*"?(\w+)"?', tb); tt = re.search(r'timing_type\s*:\s*"?(\w+)"?', tb)
            key = (name.split('[')[0], rp.group(1) if rp else '?', tt.group(1) if tt else 'comb')
            v = tables(tb, 'cell_rise') + tables(tb, 'cell_fall') + tables(tb, 'rise_constraint') + tables(tb, 'fall_constraint')
            if v:
                lo, hi = res.get(key, (1e9, -1e9)); res[key] = (min(lo, min(v)), max(hi, max(v)))
    minper = re.findall(r'min_period\s*:\s*([\d.]+)', txt)
    print(f"== {os.path.basename(f)}\ncell {cell}  area {area:.1f} um2  OC process={proc.group(1) if proc else '?'} V={volt.group(1) if volt else '?'} T={temp.group(1) if temp else '?'}  min_period={sorted(set(minper))}")
    for k in sorted(res):
        if k[0].startswith(('dout', 'addr', 'din', 'csb', 'web', 'wmask')):
            print(f"  {k[0]:8s} rel {k[1]:6s} {k[2]:14s} {res[k][0]:.3f} .. {res[k][1]:.3f} ns")
