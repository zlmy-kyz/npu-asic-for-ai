"""Checks two sets of numbers of the sign-off definition against the PDK libraries of the 1024x64 SRAM:
1. max_transition of the input pins in the slow, typical and fast library
2. how optimistic the hold time of the fast library can be, because it is made for -55 C and the cells for -40 C:
   the whole difference from typical (25 C) to fast (-55 C) is taken as temperature and 15/80 of it is used
   (ISSUES_npu_v0.md, item 77 of the PC side). Bilinear interpolation, only where both tables have values.
usage (container): check_sram_lib.py"""
import gzip, itertools, re
D = "/foss/pdks/ihp-sg13g2/libs.ref/sg13g2_sram/lib/RM_IHPSG13_1P_1024x64_c2_bm_bist_%s.lib.gz"
F = {"slow": "slow_1p08V_125C", "typ": "typ_1p20V_25C", "fast": "fast_1p32V_m55C"}


def parse(text):
    """liberty group tree: (name, args, attributes, children)"""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S).replace("\\\n", " ")
    root = ("root", "", {}, []); stack = [root]
    for m in re.finditer(r'(\w+)\s*\(((?:[^()"]|"[^"]*")*)\)\s*\{|(\w+)\s*:\s*("[^"]*"|[^;{}\n]+)\s*;?|(\w+)\s*\(((?:[^()"]|"[^"]*")*)\)\s*;?|\}', text):
        if m[1]: g = (m[1], m[2].strip().strip('"'), {}, []); stack[-1][3].append(g); stack.append(g)
        elif m[3]: stack[-1][2][m[3]] = m[4].strip().strip('"')
        elif m[5]: stack[-1][2].setdefault(m[5], m[6])
        else: stack.pop()
    assert len(stack) == 1, "braces do not match"
    return root[3][0]


num = lambda s: [float(x) for x in re.findall(r"-?[\d.]+(?:[eE][-+]?\d+)?", s)]
def walk(g, d=()):
    for c in g[3]: yield c, d + (g,); yield from walk(c, d + (g,))


L = {k: parse(gzip.open(D % v, "rt").read()) for k, v in F.items()}
base = lambda n: re.sub(r"\[.*", "", n)
print("== max_transition (ns), input pins: pin | " + " | ".join(F))
T = {}; U = {}
for k, l in L.items():
    U[k] = {a: l[2].get(a) for a in ("time_unit", "slew_derate_from_library", "slew_lower_threshold_pct_rise", "slew_upper_threshold_pct_rise", "default_max_transition")}
    for g, up in walk(l):
        if g[0] not in ("pin", "bus"): continue
        att = dict(up[-1][2] if up[-1][0] == "bus" else {}); att.update(g[2])
        if att.get("direction") == "input": T.setdefault(base(g[1]), {}).setdefault(k, set()).add(att.get("max_transition"))
for p in sorted(T): print(f"| {p} | " + " | ".join(",".join(str(x) for x in sorted(T[p].get(k, {'-'}), key=str)) for k in F) + " |")
print(U)


def hold(l):
    templ = {g[1]: g for g in l[3] if g[0] in ("lu_table_template",)}; r = {}
    for g, up in walk(l):
        if g[0] not in ("rise_constraint", "fall_constraint"): continue
        t = up[-1]; pin = next(x for x in reversed(up) if x[0] in ("pin", "bus"))
        if "hold" not in t[2].get("timing_type", ""): continue
        i = [num(g[2].get(f"index_{n}") or templ[g[1]][2][f"index_{n}"]) for n in (1, 2)]; v = num(g[2]["values"]); assert len(v) == len(i[0]) * len(i[1])
        r.setdefault((base(pin[1]), g[0], t[2].get("related_pin")), []).append((i, v))
    return r


def at(tab, x, y):
    (a, b), v = tab; n = len(b)
    def loc(z, q): j = max(0, min(len(z) - 2, sum(c <= q for c in z) - 1)); return j, (q - z[j]) / (z[j + 1] - z[j])
    i, s = loc(a, x); j, t = loc(b, y); w = lambda p, q: v[p * n + q]
    return (1 - s) * ((1 - t) * w(i, j) + t * w(i, j + 1)) + s * ((1 - t) * w(i + 1, j) + t * w(i + 1, j + 1))


H = {k: hold(L[k]) for k in ("typ", "fast")}
print("== hold: pin | edge | largest 15/80 x (typ - fast), ns | clock slew, data slew order as in the library | typ | fast")
for key in sorted(H["fast"]):
    if key[0] not in ("A_DIN", "A_ADDR", "A_MEN", "A_WEN", "A_REN", "A_BM"): continue
    best = None; assert len(H["typ"][key]) == len(H["fast"][key]), key
    for a, b in zip(H["typ"][key], H["fast"][key]):
        ax = []
        for d in (0, 1):
            lo, hi = max(a[0][d][0], b[0][d][0]), min(a[0][d][-1], b[0][d][-1]); ax.append(sorted({x for x in a[0][d] + b[0][d] if lo <= x <= hi}))
        for x, y in itertools.product(*ax):
            t, f = at(a, x, y), at(b, x, y); q = ((t - f) * 15 / 80, x, y, t, f)
            if best is None or q[0] > best[0]: best = q
    print(f"| {key[0]} | {key[1][:4]} | {key[2]} | {best[0]:.4f} | {best[1]:.4f}, {best[2]:.4f} | {best[3]:.3f} | {best[4]:.3f} | tables {len(H['fast'][key])}")
