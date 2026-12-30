"""The two extra flip-flops of u_dma that copy a memory read address: proves that they load
the same value as load_i / done_i, by trying every value of all signals their inputs
depend on. usage (container): check_dup_ffs.py <run>"""
import gzip, re, sys
import numpy as np
from netlist_nv0 import Netlist, PDK
N = Netlist(sys.argv[1]); C = N.cells
lib = gzip.open(f"{PDK}/ez130_8t/lib/ez130_8t_ss_1p08v_125c.lib.gz", "rt").read(); pos = {m.group(1): m.end() for m in re.finditer(r'^\s*cell\s*\(\s*"?(\w+)"?\s*\)', lib, re.M)}
func = lambda t: re.compile(r'\bfunction\s*:\s*"([^"]*)"').search(lib, pos[t]).group(1)
drv = {b: c for c, v in C.items() for p, bb in v["connections"].items() if v["port_directions"][p] == "output" for b in bb if isinstance(b, int)}


def support(b, s):
    if not isinstance(b, int): return
    if b not in drv or N.is_ff(drv[b]) or N.is_mem(drv[b]): s.add(b); return
    c = C[drv[b]]
    for p, bb in c["connections"].items():
        if c["port_directions"][p] == "input": support(bb[0], s)


def value(b, env):
    if not isinstance(b, int): return np.full_like(next(iter(env.values())), b == "1")
    if b not in env:
        c = C[drv[b]]; f = func(c["type"]).replace("!", "~").replace("*", "&").replace("+", "|")
        env[b] = eval(re.sub(r"[A-Za-z]\w*", lambda m: f"v['{m.group(0)}']", f), {"v": {p: value(bb[0], env) for p, bb in c["connections"].items() if c["port_directions"][p] == "input"}})
    return env[b]


def loads(c): return C[c]["connections"]["D"][0]
ffs = {c: N.reg(c) for c in C if N.is_ff(c)}
extra = [c for c, (n, b) in ffs.items() if re.fullmatch(r"u_dma\._\d+_", n)]
assert len(extra) == 2, extra
ok = 0


def own(e):
    s = set(); support(loads(e), s); return s


for e in extra:
    for n in ("load_i", "done_i", "push_i"):
        o = [c for c, r in ffs.items() if r == (f"u_dma.{n}", 0)][0]; s = set(); support(loads(e), s); support(loads(o), s); s = sorted(s); k = len(s)
        if C[o]["connections"]["Q"][0] not in {b for b in s if b in own(e)}: print(f"{e} does not depend on {n}"); continue
        assert k <= 24, k
        i = np.arange(1 << k, dtype=np.uint32); env = {b: (i >> j & 1).astype(bool) for j, b in enumerate(s)}
        # only states in which the copy already equals the original; both are reset together
        qe, qo = C[e]["connections"]["Q"][0], C[o]["connections"]["Q"][0]; m = np.ones(1 << k, bool)
        if qe in env and qo in env: m = env[qe] == env[qo]
        d = int((value(loads(e), dict(env)) != value(loads(o), dict(env)))[m].sum())
        rst = [b for b in s if any(x[0] == "core_rst_n" for x in N.names[b])]
        r0 = ~env[rst[0]] if rst else None; res = r0 is not None and not value(loads(e), dict(env))[r0].any() and not value(loads(o), dict(env))[r0].any()
        print(f"{e} against {n}: {k} signals, {int(m.sum())} cases, {d} different, both 0 in reset: {res}"); ok += d == 0 and bool(res)
print("OK" if ok == 2 else "FAIL"); sys.exit(ok != 2)
