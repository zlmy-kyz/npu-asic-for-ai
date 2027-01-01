#!/usr/bin/env python3
"""Equivalence of two descriptions of npu_top with every flip-flop cut open and the SRAMs as black boxes (TASK.md, step 4).
usage (container): lec.py GOLD GATE PAIRING.txt OUT_DIR [--job-map 0,2,1,3] [--only REGEX]
GOLD   RTL as Yosys JSON (gold.ys), or a netlist of EZ130 cells (.v)        GATE   a netlist of EZ130 cells (.v)
Names of the flip-flops of a netlist: the names of their Q nets; with NETLIST.json next to NETLIST (Yosys, same cells) also the aliases in it.

Both sides are turned into one and-inverter graph here, in this script: word-level cells by the rules of the Yosys manual,
library cells by the functions of the liberty file. So nothing that the synthesis ran (techmap, abc, booth) is trusted.
Every flip-flop output and every A_DOUT bit is a free input shared by both sides; every flip-flop input, SRAM input pin and port
is a point that is proved on its own: first random simulation (a difference found there is a real one, with its input values),
then abc ("&cec", and "cec" with more time for what it leaves open). Verdict per point: equal, DIFFERENT or NOT FINISHED. Exit code 0 only if everything is proved.

Pairing: by register name; what has no partner must be in PAIRING.txt, one register per line, and anything else is an error:
  alias  <gold> <gate>     same register under another name
  const  <gold> <0|1>      always this constant: assumed for all of them together, and proved for the next state of each
  merge  <gold> <gold2>    always equal to gold2, which is paired: same free input; next state proved equal too
  unused <gold>            stays a free input of the gold side only; all points have to hold for any value of it
  copy   <gate> <gold>     a second copy in the netlist: same free input; its next state is a point; both must be 0 after reset
  job    <gold> <gate>     the recoded register of npu_dma, see prove_job()"""
import argparse, collections, functools, glob, hashlib, json, os, random, re, subprocess, sys, time
sys.setrecursionlimit(1 << 20)
ap = argparse.ArgumentParser(); [ap.add_argument(x) for x in ("gold", "gate", "pairing", "out")]; ap.add_argument("--job-map", default="0,2,1,3"); ap.add_argument("--only"); ap.add_argument("--time", type=int, default=300); ap.add_argument("--par", type=int, default=1); ap.add_argument("--no-sim", action="store_true", help="counter-example for the abc step: leave the simulation out"); ap.add_argument("--quick", action="store_true", help="counter-examples: stop once simulation has found a difference")
a = ap.parse_args(); os.makedirs(a.out, exist_ok=True); T0 = time.time()
LIB = "/foss/pdks/ihp-sg13g2/libs.ref/ez130_8t/lib/ez130_8t_tt_1p20v_25c.lib.gz"; MAC = "RM_IHPSG13_1P_1024x64_c2_bm_bist"
SRAM_IN = {"A_MEN": 1, "A_WEN": 1, "A_REN": 1, "A_ADDR": 10, "A_DIN": 64, "A_DLY": 1, "A_BM": 64, "A_BIST_CLK": 1, "A_BIST_EN": 1, "A_BIST_MEN": 1, "A_BIST_WEN": 1, "A_BIST_REN": 1, "A_BIST_ADDR": 10, "A_BIST_DIN": 64, "A_BIST_BM": 64}
assert sum(SRAM_IN.values()) == 285
log = open(a.out + "/lec.log", "w")
def say(*x): print(*x, flush=True); print(*x, file=log, flush=True)
def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()

# ---- and-inverter graph: literal = 2 * node + inverted; node 0 is the constant 0 ----
F0 = [0]; F1 = [0]; PI = {}; PINAME = {}; HASH = {}
def pi(n):
    if n not in PI: PI[n] = len(F0); PINAME[PI[n]] = n; F0.append(-1); F1.append(-1)
    return 2 * PI[n]
def AND(x, y):
    if x > y: x, y = y, x
    if x == 0 or x == y ^ 1: return 0
    if x == 1 or x == y: return y
    k = x << 32 | y; r = HASH.get(k)
    if r is None: r = HASH[k] = len(F0); F0.append(x); F1.append(y)
    return 2 * r
def OR(x, y): return AND(x ^ 1, y ^ 1) ^ 1
def XOR(x, y): return OR(AND(x, y ^ 1), AND(x ^ 1, y))
def MUX(s, x1, x0): return x0 if x0 == x1 else OR(AND(s, x1), AND(s ^ 1, x0))
def ANDS(v): return functools.reduce(AND, v, 1)
def ORS(v): return functools.reduce(OR, v, 0)
def add(x, y, c=0):
    r = []
    for p, q in zip(x, y): h = XOR(p, q); r.append(XOR(h, c)); c = OR(AND(p, q), AND(h, c))
    return r, c

# ---- RTL side: word-level cells ----
def ext(v, w, s): return (v + [v[-1] if s and v else 0] * w)[:w]
def cell(c, I):
    """outputs of one Yosys cell, I: port -> literals"""
    t = c["type"]; P = c["parameters"]; g = lambda k: int(str(P.get(k, 0)), 2) if k in P else 0
    A = I.get("A", []); B = I.get("B", []); sa, sb = g("A_SIGNED"), g("B_SIGNED"); W = g("Y_WIDTH") or len(A); s = sa and sb if "B" in I else sa
    if t in ("$add", "$sub"): x, y = ext(A, W, s), ext(B, W, s); return add(x, [q ^ (t == "$sub") for q in y], int(t == "$sub"))[0]
    if t == "$neg": return add([0] * W, [q ^ 1 for q in ext(A, W, sa)], 1)[0]
    if t == "$mul":      # rows of partial products; the top row of a signed B counts negative
        x = ext(A, W, s); r = [0] * W
        for i, b in enumerate(B[:W]):
            row = [0] * i + [AND(b, q) for q in x[:W - i]]
            r = add(r, [q ^ 1 for q in row], 1)[0] if s and i == len(B) - 1 else add(r, row)[0]
        assert not s or len(B) <= W; return r
    if t in ("$eq", "$ne", "$lt", "$le", "$gt", "$ge"):
        n = max(len(A), len(B)); x, y = ext(A, n, s), ext(B, n, s)
        if t in ("$eq", "$ne"): r = ORS([XOR(p, q) for p, q in zip(x, y)]) ^ (t == "$eq")
        else:
            if t in ("$gt", "$le"): x, y = y, x
            if s: x, y = x[:-1] + [x[-1] ^ 1], y[:-1] + [y[-1] ^ 1]
            lt = add(x, [q ^ 1 for q in y], 1)[1] ^ 1; r = lt ^ (t in ("$le", "$ge"))
        return [r] + [0] * (W - 1)
    if t in ("$logic_and", "$logic_or", "$logic_not", "$reduce_or", "$reduce_bool", "$reduce_and"):
        x, y = ORS(A), ORS(B); r = {"$logic_and": lambda: AND(x, y), "$logic_or": lambda: OR(x, y), "$logic_not": lambda: x ^ 1, "$reduce_and": lambda: ANDS(A)}.get(t, lambda: x)(); return [r] + [0] * (W - 1)
    if t in ("$shl", "$sshl", "$shr", "$sshr"):
        n = max(W, len(A)); v = ext(A, n, sa); fill = v[-1] if t == "$sshr" and sa else 0; assert not sb
        for i, b in enumerate(B):
            k = min(1 << i, n); m = [0] * k + v[:n - k] if "shl" in t else v[k:] + [fill] * k; v = [MUX(b, p, q) for p, q in zip(m, v)]
        return v[:W]
    if t == "$pmux":
        S = I["S"]; W = len(A); none = ORS(S) ^ 1; return [OR(AND(none, A[i]), ORS([AND(z, B[k * W + i]) for k, z in enumerate(S)])) for i in range(W)]
    if t == "$bmux":
        v = A
        for z in I["S"]: n = len(v) // 2; w = len(A) >> len(I["S"]); v = [MUX(z, v[(2 * (i // w) + 1) * w + i % w], v[2 * (i // w) * w + i % w]) for i in range(n)]
        return v
    sys.exit(f"cell type {t} is not supported")
BITWISE = {"$and": AND, "$or": OR, "$xor": XOR, "$xnor": lambda x, y: XOR(x, y) ^ 1}
class Gold:
    side = "gold"
    def __init__(s, f):
        m = json.load(open(f))["modules"]["npu_top"]; s.cells = m["cells"]; s.drv = {}; al = {}; s.val = {}; s.x = 0; s.und = []
        for n, c in s.cells.items():
            if c["type"] in ("$buf", "$pos") and len(c["connections"]["Y"]) == len(c["connections"]["A"]): al.update(zip(c["connections"]["Y"], c["connections"]["A"]))
        def R(b):
            while b in al: b = al[b]
            return b
        for c in s.cells.values():
            for p, v in c["connections"].items(): c["connections"][p] = [R(b) for b in v]
        s.ff = []; s.mac = {}; s.clk = m["ports"]["clk"]["bits"][0]; names = collections.defaultdict(set)
        for n, v in m["netnames"].items():
            if not v.get("hide_name"):
                for i, b in enumerate(v["bits"]):
                    if isinstance(R(b), int): names[R(b)].add(n if len(v["bits"]) == 1 else f"{n}[{i + v.get('offset', 0)}]")
        s.nm = names
        for n, c in s.cells.items():
            t = c["type"]; C = c["connections"]
            if t == "$dff":
                inv = int(c["parameters"]["CLK_POLARITY"], 2) != 1
                for i, (d, q) in enumerate(zip(C["D"], C["Q"])): s.ff.append((f"{n}#{i}", q, d, (C["CLK"][0], inv), names[q])); s.drv[q] = ("ff", None, None)
            elif t == MAC: s.mac[n.replace("\\", "")] = C; [s.drv.__setitem__(b, ("dout", n.replace("\\", ""), i)) for i, b in enumerate(C["A_DOUT"])]
            elif t not in ("$buf", "$pos"):
                assert "dff" not in t and "latch" not in t and "mem" not in t and list(c["port_directions"].values()).count("output") == 1, t
                for i, b in enumerate(C["Y"]): s.drv[b] = ("cell", n, i)
        s.out = {}
        for n, p in m["ports"].items():
            for i, b in enumerate(p["bits"]):
                q = n if len(p["bits"]) == 1 else f"{n}[{i}]"
                if p["direction"] == "input": s.val[b] = pi(q)
                else: s.out[q] = R(b)
    def clock(s, k): b, inv = k; return None if b == s.clk and not inv else f"clock is {'inverted' if b == s.clk else 'not clk'}"
    def lit(s, b):
        if isinstance(b, str):
            if b in "01": return int(b)
            s.x += 1; return pi(f"gold x {s.x}")
        r = s.val.get(b)
        if r is None:
            k, n, i = s.drv.get(b, ("none", 0, 0)); assert k != "ff", b
            if k == "dout": r = pi(f"{n}/A_DOUT[{i}]")
            elif k == "none": s.x += 1; r = pi(f"gold undriven {b}"); s.und.append(min(s.nm.get(b, {f"#{b}"}), key=len))      # left free, and listed
            else:
                c = s.cells[n]; C = c["connections"]; t = c["type"]; P = c["parameters"]
                if t in BITWISE or t == "$not" or t == "$mux":
                    at = lambda p: (lambda v: s.lit(v[i]) if i < len(v) else s.lit(v[-1]) if int(P.get(p + "_SIGNED", "0"), 2) and (p == "A" and t == "$not" or int(P["A_SIGNED"], 2) and int(P["B_SIGNED"], 2)) else 0)(C[p])
                    r = MUX(s.lit(C["S"][0]), at("B"), at("A")) if t == "$mux" else at("A") ^ 1 if t == "$not" else BITWISE[t](at("A"), at("B"))
                else:
                    o = cell(c, {p: [s.lit(x) for x in v] for p, v in C.items() if p != "Y"}); assert len(o) == len(C["Y"]), t
                    for y, v in zip(C["Y"], o): s.val[y] = v
                    return s.val[b]
            s.val[b] = r
        return r

# ---- netlist side: library cells by their liberty functions ----
def liberty():
    import gzip
    t = gzip.open(LIB, "rt").read(); r = {}
    for m in re.finditer(r'^\s*cell\s*\(\s*"?(\w+)"?\s*\)\s*\{', t, re.M):
        n = t.find("\n  cell", m.end()); b = t[m.end():n if n > 0 else len(t)]; r[m[1]] = {"seq": bool(re.search(r"^\s*(ff|latch|statetable)\s*\(", b, re.M)), "fn": {p[1]: p[2] for p in re.finditer(r'^\s*pin\s*\(\s*"?(\w+)"?\s*\)\s*\{(?:(?!^\s*pin\s*\().)*?^\s*function\s*:\s*"([^"]*)"', b, re.M | re.S)}}
    return r
def parse(f):
    """liberty expression -> nested tuples; ! ' before * & juxtaposition before ^ before + |"""
    tk = re.findall(r"\w+|[!()*&+|^']", f); i = 0
    def atom():
        nonlocal i
        x = tk[i]; i += 1
        if x == "!": r = ("!", atom())
        elif x == "(": r = ors(); assert tk[i] == ")"; i += 1
        else: assert re.match(r"\w", x), f; r = int(x) if x in "01" else x
        while i < len(tk) and tk[i] == "'": i += 1; r = ("!", r)
        return r
    def ands():
        nonlocal i
        r = atom()
        while i < len(tk) and tk[i] not in ")+|^": i += tk[i] in "*&"; r = ("&", r, atom())
        return r
    def xors():
        nonlocal i
        r = ands()
        while i < len(tk) and tk[i] == "^": i += 1; r = ("^", r, ands())
        return r
    def ors():
        nonlocal i
        r = xors()
        while i < len(tk) and tk[i] in "+|": i += 1; r = ("|", r, xors())
        return r
    r = ors(); assert i == len(tk), f; return r
def fv(e, g):
    if isinstance(e, int): return e
    if isinstance(e, str): return g(e)
    return fv(e[1], g) ^ 1 if e[0] == "!" else {"&": AND, "|": OR, "^": XOR}[e[0]](fv(e[1], g), fv(e[2], g))
L = liberty(); FN = {}
SKIP = re.compile(r"^(FILLER\d+|WELLTAP|DECAP\d+|ANTENNA\w*)$")
class Gate:
    def __init__(s, f, side="gate"):
        s.side = side; t = open(f).read(); t = t[t.index("module npu_top"):]; s.val = {}; s.drv = {}; s.ff = []; s.mac = {}; s.out = {}; al = {}; s.nskip = 0
        cl = lambda x: x.strip().replace("\\", "").replace(" ", "")
        for l, r in re.findall(r"^\s*assign\s+(.*?)\s*=\s*(.*?)\s*;", t, re.M): assert "{" not in l; al[cl(l)] = cl(r)
        def R(b):
            while b in al: b = al[b]
            return b
        con = re.compile(r"\.(\\\S+ |[A-Za-z_]\w*)\s*\(\s*(\{.*?\}|[^(){}]*?)\s*\)", re.S)
        for m in re.finditer(r"^\s*([A-Z][A-Za-z0-9_]*)\s+(\\\S+ |[A-Za-z_][\w$]*)\s*\((\s*\..*?)\);", t, re.M | re.S):
            c, n = m[1], cl(m[2])
            if SKIP.match(c) : s.nskip += 1; continue
            C = {p.strip(): x for p, x in con.findall(m[3])}
            if c == MAC:
                q = {}
                for p, x in C.items(): q[p] = [R(cl(y)) for y in x.strip("{}").split(",")][::-1]
                s.mac[n] = q; [s.drv.__setitem__(b, ("dout", n, i)) for i, b in enumerate(q["A_DOUT"])]; continue
            assert c in L, f"cell {c} is not in the library"; C = {p: R(cl(x)) for p, x in C.items() if x.strip()}
            if L[c]["seq"] or c.startswith(("DFF", "LAT", "CG")):
                assert re.match(r"^DFFQX\w+$", c), f"flip-flop type {c} is not allowed"; assert set(C) == {"CK", "D", "Q"}, (n, C); s.ff.append((n, C["Q"], C["D"], (C["CK"], False), {C["Q"]})); s.drv[C["Q"]] = ("ff", None, None); continue
            for p, x in C.items():
                if p in L[c]["fn"]: assert x not in s.drv, x; s.drv[x] = ("cell", (c, C), p)
        h = t[:t.index(");")]
        for d, hi, lo, n in re.findall(r"^\s*(input|output)\s+(?:\[(\d+):(\d+)\]\s+)?(\S+?)\s*;", t, re.M):
            for q in [n] if not hi else [f"{n}[{i}]" for i in range(int(lo), int(hi) + 1)]:
                if d == "input": s.val[q] = pi(q)
                else: s.out[q] = R(q)
        j = f + ".json"
        if os.path.exists(j):      # aliases, for the names only
            m = json.load(open(j))["modules"]["npu_top"]; nm = collections.defaultdict(set)
            for n, v in m["netnames"].items():
                for i, b in enumerate(v["bits"]): nm[b].add(n if len(v["bits"]) == 1 else f"{n}[{i + v.get('offset', 0)}]")
            s.ff = [(n, q, d, k, nm[m["cells"][n]["connections"]["Q"][0]] | z) if n in m["cells"] else (n, q, d, k, z) for n, q, d, k, z in s.ff]
    def clock(s, k):
        b, inv = k; h = 0
        while b != "clk":
            d = s.drv.get(b)
            if not d or d[0] != "cell": return f"clock net {b} does not come from clk"
            (c, C), p = d[1], d[2]; e = FN.setdefault(L[c]["fn"][p], parse(L[c]["fn"][p]))
            if e == "A": pass
            elif e == ("!", "A"): inv = not inv
            else: return f"clock goes through {c}"
            b = C["A"]; h += 1
            if h > 1000: return "clock loop"
        return "clock is inverted" if inv else None
    def lit(s, b):
        if b in ("1'b0", "1'h0"): return 0
        if b in ("1'b1", "1'h1"): return 1
        r = s.val.get(b)
        if r is None:
            assert b in s.drv, f"{s.side}: net {b} has no driver"; k, n, i = s.drv[b]; assert k != "ff", b
            if k == "dout": r = pi(f"{n}/A_DOUT[{i}]")
            else: c, C = n; e = FN.setdefault(L[c]["fn"][i], parse(L[c]["fn"][i])); r = fv(e, lambda p: s.lit(C[p]))
            s.val[b] = r
        return r

# ---- read, clocks, pairing ----
say("# gold", a.gold, sha(a.gold)); say("# gate", a.gate, sha(a.gate)); say("# pairing", a.pairing, sha(a.pairing))
G = Gold(a.gold) if a.gold.endswith(".json") else Gate(a.gold, "gold"); N = Gate(a.gate); err = []
for s in (G, N):
    bad = [(n, w) for n, q, d, k, z in s.ff if (w := s.clock(k))] + [(f"{n}/A_CLK", w) for n, C in s.mac.items() if (w := s.clock((C["A_CLK"][0], False)))]
    say(f"{s.side}: {len(s.ff)} flip-flops, {len(s.mac)} SRAMs; clock pins traced to clk {len(s.ff) + len(s.mac) - len(bad)}, wrong {len(bad)}"); err += [f"{s.side}: {n}: {w}" for n, w in bad]
if sorted(G.mac) != sorted(N.mac): err.append(f"SRAM names differ: {sorted(G.mac)} {sorted(N.mac)}")
TAB = collections.defaultdict(list)
for l in open(a.pairing):
    w = l.split("#")[0].split()
    if w: TAB[w[0]].append(w[1:])
if not isinstance(G, Gold): TAB.clear()
gi = {x: k for k, f in enumerate(G.ff) for x in f[4]}; ni = collections.defaultdict(set)
for k, f in enumerate(N.ff): [ni[x].add(k) for x in f[4]]
if not isinstance(G, Gold): gi = {f[0]: k for k, f in enumerate(G.ff)}; ni = {f[0]: {k} for k, f in enumerate(N.ff)}; G.ff = [(*f[:4], {f[0]}) for f in G.ff]     # two netlists: by instance
nm = lambda f: min(f[4], key=lambda x: (len(x), x)) if f[4] else f[0]
def g_of(x):
    if x not in gi: err.append(f"table: no gold register {x}"); return None
    return gi[x]
def n_of(x):
    if len(ni.get(x, ())) != 1: err.append(f"table: {len(ni.get(x, ()))} gate registers {x}"); return None
    return next(iter(ni[x]))
kind = {}; gk = {}; nk = {}      # gold index -> class, gate index -> class
def cls(d, k, v, s):
    if k is None: return
    if k in d: err.append(f"{s} {nm((G if s == 'gold' else N).ff[k])} is in two classes: {d[k][0]}, {v[0]}")
    d[k] = v
for g, n in TAB["alias"]: cls(gk, g_of(g), ("pair", n_of(n)), "gold"); cls(nk, n_of(n), ("pair", g_of(g)), "gate")
for g, c in TAB["const"]: cls(gk, g_of(g), ("const", int(c)), "gold")
for g, h in TAB["merge"]: cls(gk, g_of(g), ("merge", g_of(h)), "gold")
for g, in TAB["unused"]: cls(gk, g_of(g), ("unused",), "gold")
for n, g in TAB["copy"]: cls(nk, n_of(n), ("copy", g_of(g)), "gate")
JG = [g_of(f"{g}[{i}]") for g, n in TAB["job"] for i in range(2)]; JN = [n_of(f"{n}[{i}]") for g, n in TAB["job"] for i in range(4)]
for k in JG: cls(gk, k, ("job",), "gold")
for k in JN: cls(nk, k, ("job",), "gate")
for k, f in enumerate(G.ff):
    if k in gk: continue
    c = set().union(*[ni.get(x, set()) for x in f[4]]) - set(nk) if f[4] else set()
    if len(c) != 1: err.append(f"gold register {nm(f)}: {len(c)} partners by name and not in the table"); continue
    n = next(iter(c)); cls(gk, k, ("pair", n), "gold"); cls(nk, n, ("pair", k), "gate")
for k, f in enumerate(N.ff):
    if k not in nk: err.append(f"gate register {nm(f)} ({f[0]}): no partner")
say("gold classes:", dict(collections.Counter(v[0] for v in gk.values())), " gate classes:", dict(collections.Counter(v[0] for v in nk.values())))
if err:
    say(f"PAIRING OR CLOCK CHECK FAILED, {len(err)} problems:"); [say("  " + e) for e in err[:60]]; sys.exit(2)

# ---- shared free inputs ----
Q = lambda k: "q " + nm(G.ff[k])
for k, f in enumerate(G.ff):
    c = gk[k]; G.val[f[1]] = c[1] if c[0] == "const" else pi(Q(c[1])) if c[0] == "merge" else pi(("gold only " if c[0] == "unused" else "gold job " if c[0] == "job" else "") + Q(k))
for k, f in enumerate(N.ff): c = nk[k]; N.val[f[1]] = pi("gate job " + nm(f)) if c[0] == "job" else pi(Q(c[1]))
def shown(k):
    """name of a pair for the report: the register inside the block that owns the flip-flop in the netlist"""
    f = N.ff[k]; o = re.sub(r"_\d+_$", "", f[0]); z = [x for x in f[4] | G.ff[nk[k][1]][4] if x.startswith(o) and not re.search(r"\._\d+_$", x)] if o else []
    return min(z, key=lambda x: (x.count(".") - o.count("."), len(x), x)) if z else o + nm(G.ff[nk[k][1]])
pts = []          # points: name, class, gold literal, gate literal
for k, f in enumerate(N.ff):
    if nk[k][0] != "job": pts.append((shown(k) + (" (copy)" if nk[k][0] == "copy" else ""), "ff", G.lit(G.ff[nk[k][1]][2]), N.lit(f[2])))
for m in sorted(G.mac):
    for p, w in SRAM_IN.items():
        assert len(G.mac[m][p]) == len(N.mac[m][p]) == w, (m, p)
        for i in range(w): pts.append((f"{m}/{p}" + (f"[{i}]" if w > 1 else ""), "sram", G.lit(G.mac[m][p][i]), N.lit(N.mac[m][p][i])))
assert sorted(G.out) == sorted(N.out); pts += [(n, "port", G.lit(G.out[n]), N.lit(N.out[n])) for n in G.out]
inv = []
for k, f in enumerate(G.ff):
    if gk[k][0] == "const": inv.append((nm(f) + f" stays {gk[k][1]}", "const", G.lit(f[2]), gk[k][1]))
    if gk[k][0] == "merge": inv.append((nm(f) + " stays equal to " + nm(G.ff[gk[k][1]]), "merge", G.lit(f[2]), G.lit(G.ff[gk[k][1]][2])))
sup = {}
def cone(ls):
    """nodes below these literals, in topological order"""
    seen = {0}; st = [l >> 1 for l in ls]
    while st:
        n = st.pop()
        if n in seen: continue
        seen.add(n)
        if F0[n] >= 0: st += [F0[n] >> 1, F1[n] >> 1]
    return sorted(seen)
def subst(ls, m):
    """copies of these literals with some free inputs (names) replaced by literals"""
    M = {PI[n]: v for n, v in m.items() if n in PI}; r = {}
    for n in cone(ls): r[n] = M.get(n, 2 * n) if F0[n] < 0 or n == 0 else AND(r[F0[n] >> 1] ^ F0[n] & 1, r[F1[n] >> 1] ^ F1[n] & 1)
    return [r[l >> 1] ^ l & 1 for l in ls]
RST = "q core_rst_n"
for k, f in enumerate(N.ff):
    if nk[k][0] == "copy":
        x = subst([N.lit(f[2]), G.lit(G.ff[nk[k][1]][2])], {RST: 0}); inv += [(nm(f) + " is 0 after reset", "reset", x[0], 0), (nm(G.ff[nk[k][1]]) + " is 0 after reset", "reset", x[1], 0)]
def prove_job():
    """Invariant: state is IDLE, or the 4 bits of the netlist are the one-hot code of the 2 bits of the RTL. Every point that looks at job
    is proved in both cases (IDLE: job anything on both sides, 16 codes in the netlist; else: matching codes), and the
    invariant is proved to hold again one clock later. After reset state is IDLE, so it holds from there on."""
    global pts, inv
    jm = [int(x) for x in a.job_map.split(",")]; IDLE = 0      # enum {IDLE, ...} in npu_dma.sv; job value v is bit jm[v]
    st = [n for n in PI if re.fullmatch(r"q (u_dma\.)?state\[\d\]", n)]; assert len(st) == 3, st
    jg = ["gold job " + Q(k) for k in JG]; jn = ["gate job " + nm(N.ff[k]) for k in JN]; sk = [gi["u_dma.state[%d]" % i] for i in range(3)]
    oh = lambda b: [AND(b[0] ^ (1 - (v & 1)), b[1] ^ (1 - (v >> 1))) for v in range(4)]
    ns = [G.lit(G.ff[k][2]) for k in sk]; idle2 = ORS(ns) ^ 1; dg = oh([G.lit(G.ff[k][2]) for k in JG]); dn = [N.lit(N.ff[k][2]) for k in JN]
    J = [(f"u_dma.job one-hot bit {jm[v]}", "ff", OR(idle2, XOR(dg[v], dn[jm[v]]) ^ 1), 1) for v in range(4)]
    P = {PI[n] for n in jg + jn}; dep = [False] * len(F0)
    for n in range(1, len(F0)): dep[n] = n in P if F0[n] < 0 else dep[F0[n] >> 1] or dep[F1[n] >> 1]
    use = lambda p: dep[p[2] >> 1] or dep[p[3] >> 1]; hot = oh([pi(x) for x in jg]); r = []
    cases = (("state IDLE", {n: 0 for n in st}), ("codes match", {jn[jm[v]]: hot[v] for v in range(4)}))
    for L0 in (pts + J, inv):
        o = []
        for p in L0:
            if not use(p) and p not in J: o.append((p[0], p[1], [(p[2], p[3])])); continue
            o.append((p[0], p[1], [tuple(subst([p[2], p[3]], m)) for _, m in cases])); JP[0] += 1
        r.append(o)
    pts, inv = r; inv += [(f"u_dma.state[{i}] is 0 (IDLE) after reset", "reset", [(x, 0)]) for i, x in enumerate(subst(ns, {RST: 0}))]
JP = [0]
if JG: prove_job()
else: pts, inv = ([(n, c, [(x, y)]) for n, c, x, y in z] for z in (pts, inv))
cnt = collections.Counter(p[1] for p in pts); say("points:", dict(cnt), "together", len(pts), "; side proofs:", dict(collections.Counter(p[1] for p in inv)), "; points that look at job, proved in two cases:", JP[0], "; undefined (x) bits of the RTL, left free:", getattr(G, "x", 0), "; graph nodes", len(F0), f"; {time.time() - T0:.0f} s")
if getattr(G, "und", None): say("nets of the RTL without a driver:", len(G.und), collections.Counter(re.sub(r"\[\d+\]", "[*]", x) for x in G.und).most_common(12))
ALL = [(n, c, x, y) for n, c, v in pts + inv for x, y in v]
if a.only: ALL = [p for p in ALL if re.search(a.only, p[0])]; say("only", len(ALL), "proofs")

# ---- 1. same node already   2. random simulation   3. abc ----
state = {}; rest = []
W = 2048; R = random.Random(1); full = (1 << W) - 1; V = [0] * len(F0)
def simulate():
    for n in range(1, len(F0)):
        if F0[n] < 0:      # mixed: fair, mostly 0, mostly 1
            z = R.random(); V[n] = R.getrandbits(W) if z < .6 else R.getrandbits(W) & R.getrandbits(W) & R.getrandbits(W) if z < .8 else R.getrandbits(W) | R.getrandbits(W)
        else: x, y = F0[n], F1[n]; V[n] = (V[x >> 1] ^ (full if x & 1 else 0)) & (V[y >> 1] ^ (full if y & 1 else 0))
val = lambda l: V[l >> 1] ^ (full if l & 1 else 0)
def witness(p, k): return {PINAME[n]: V[n] >> k & 1 for n in cone([p[2], p[3]]) if n and F0[n] < 0}
todo = [i for i, p in enumerate(ALL) if p[2] != p[3]]; same = len(ALL) - len(todo); W_ = {}
for rnd in range(0 if a.no_sim else 4):
    simulate(); o = []
    for i in todo:
        d = val(ALL[i][2]) ^ val(ALL[i][3])
        if d: state[i] = "DIFFERENT"; W_[i] = witness(ALL[i], (d & -d).bit_length() - 1)
        else: o.append(i)
    todo = o
say(f"same node in both: {same}; different in simulation: {len(W_)}; for abc: {len(todo)}; {time.time() - T0:.0f} s")
if a.quick and W_: state.update({i: "NOT FINISHED" for i in todo}); todo = []
def aiger(f, outs, pis):
    nodes = cone(outs); ids = {0: 0}; names = []
    for n in pis: ids[n] = len(ids)
    ands = [n for n in nodes if n and F0[n] >= 0]
    for n in ands: ids[n] = len(ids)
    m = lambda l: 2 * ids[l >> 1] + (l & 1); b = bytearray()
    def enc(x):
        while x > 127: b.append(x & 127 | 128); x >>= 7
        b.append(x)
    for n in ands: l = 2 * ids[n]; y, z = sorted((m(F0[n]), m(F1[n])), reverse=True); enc(l - y); enc(y - z)
    with open(f, "wb") as h: h.write(f"aig {len(ids) - 1} {len(pis)} 0 {len(outs)} {len(ands)}\n".encode() + "".join(f"{m(l)}\n" for l in outs).encode() + bytes(b) + b"".join(f"i{i} i{i}\n".encode() for i in range(len(pis))) + b"".join(f"o{i} o{i}\n".encode() for i in range(len(outs))))
def cec(tag, ix, t):
    """start abc on a group; returns (process, files)"""
    pis = [n for n in cone([l for i in ix for l in ALL[i][2:4]]) if n and F0[n] < 0]; f = f"{a.out}/{tag}"; aiger(f + "_a.aig", [ALL[i][2] for i in ix], pis); aiger(f + "_b.aig", [ALL[i][3] for i in ix], pis)
    return subprocess.Popen(["yosys-abc", "-c", f"{'&cec -C 1000000' if t <= a.time else 'cec -n -C 1000000'} -T {t} {f}_a.aig {f}_b.aig"], stdout=open(f + ".txt", "w"), stderr=subprocess.STDOUT), f, ix, time.time()
def shape(ix):
    """the graph below both sides of these points, with nodes and free inputs numbered in the order of a walk from the points: two
    groups with the same shape are the same problem with other input names (the 64 PEs), so one proof is enough"""
    num = {0: 0}; h = hashlib.sha256(); ls = [l for i in ix for l in ALL[i][2:4]]
    for l in ls:
        st = [l >> 1]
        while st:
            n = st[-1]
            if n in num: st.pop(); continue
            if F0[n] < 0: num[n] = len(num); h.update(b"i"); st.pop(); continue
            k = [x >> 1 for x in (F0[n], F1[n]) if x >> 1 not in num]
            if k: st += k[::-1]; continue
            num[n] = len(num); h.update(b"%d,%d;" % (2 * num[F0[n] >> 1] + (F0[n] & 1), 2 * num[F1[n] >> 1] + (F1[n] & 1))); st.pop()
        h.update(b"o%d;" % (2 * num[l >> 1] + (l & 1)))
    return h.hexdigest()
known = set(); reused = 0
def key(n):
    m = re.match(r"(u_array\.g_row\[\d\]\.g_col\[\d\]|u_pp\.g_lane\[\d\]\.(?:u_lane\.)?\w+|u_buf\.g_\w+\[\d\]|[\w.]+)", n); return m[1] if m else n
grp = collections.defaultdict(list)
for i in todo: grp[key(ALL[i][0])].append(i)
Qd = []; cur = []
for k, v in sorted(grp.items()):
    for j in range(0, len(v), 64): Qd.append((v[j:j + 64], a.time))
# small groups together
m = []; Qd.sort(key=lambda q: len(q[0]))
while Qd and len(Qd[0][0]) < 16:
    x = Qd.pop(0)[0]; m += x
    if len(m) >= 64: Qd.append((m, a.time)); m = []
if m: Qd.append((m, a.time))
say(len(Qd), "groups"); live = []; n = 0; slow = []
while Qd or live:
    while Qd and len(live) < a.par:
        ix, t = Qd.pop(0); z = shape(ix)
        if z in known: reused += len(ix); [state.__setitem__(i, "equal") for i in ix]; continue
        n += 1; live.append((*cec(f"g{n}", ix, t), t, z))
    time.sleep(.05)
    for l in live[:]:
        p, f, ix, s0, t, z = l
        if p.poll() is None: continue
        live.remove(l); o = open(f + ".txt").read(); dt = time.time() - s0
        if "Networks are equivalent" in o and p.returncode == 0: known.add(z); [state.__setitem__(i, "equal") for i in ix]; slow.append((dt, len(ix), ALL[ix[0]][0]))
        elif len(ix) > 1:      # halves, until each one that is different or not finished stands alone
            k = len(ix) // 2; Qd += [(ix[:k], t), (ix[k:], t)]
        elif "NOT EQUIVALENT" not in o and t == a.time: Qd.append((ix, 4 * t))      # alone and not finished: the other engine, more time
        else: state[ix[0]] = "DIFFERENT" if "NOT EQUIVALENT" in o else "NOT FINISHED"; say(f"  {ALL[ix[0]][0]}: {state[ix[0]]} ({dt:.0f} s)")
        if dt > 60 or n % 40 == 0: say(f"  {sum(v == 'equal' for v in state.values())} of {len(todo)} proved, {len(Qd)} groups to go; {time.time() - T0:.0f} s")
        for e in ("_a.aig", "_b.aig", ".txt"): os.remove(f + e)
say("points proved by a proof of the same shape:", reused); slow.sort(reverse=True); say("slowest groups (s, points, first):", [(round(x), y, z) for x, y, z in slow[:6]])
bad = {i: v for i, v in state.items() if v != "equal"}; c = collections.Counter(bad.values()); names = sorted({ALL[i][0] for i in bad if bad[i] == "DIFFERENT"})
for i in list(W_)[:40]: say("  DIFFERENT:", ALL[i][0], "with", {k: v for k, v in list(W_[i].items())[:12]})
NP = {ALL[i][0] for i in bad}; okp = sum(p[0] not in NP for p in pts); oki = sum(p[0] not in NP for p in inv)
json.dump({"gold": [a.gold, sha(a.gold)], "gate": [a.gate, sha(a.gate)], "points": len(pts), "points_equal": okp, "side_proofs": len(inv), "side_proofs_done": oki, "different": names, "not_finished": sorted({ALL[i][0] for i in bad if bad[i] != "DIFFERENT"}), "seconds": round(time.time() - T0)}, open(a.out + "/result.json", "w"), indent=1)
say(f"points proved equal {okp} of {len(pts)}; side proofs {oki} of {len(inv)}; DIFFERENT {len(names)} {names[:20]}; NOT FINISHED {len({ALL[i][0] for i in bad if bad[i] != 'DIFFERENT'})}; {time.time() - T0:.0f} s")
ok = not bad and not a.only; say("EQUIVALENT" if ok else "NOT EQUIVALENT" if names else "NOT PROVED"); sys.exit(0 if ok else 1)
