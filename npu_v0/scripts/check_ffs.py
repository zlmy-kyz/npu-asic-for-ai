"""Flip-flops of npu_pp and npu_ctrl, register by register: width in the RTL (7d43014) against
the netlist, and the registers that are copies on purpose. Every difference is listed.
usage (container): check_ffs.py <run>"""
import collections, re, sys
from netlist_nv0 import Netlist
N = Netlist(sys.argv[1]); T = N.top == "npu_top"; pre = "u_pp." if T else ""
R = collections.defaultdict(list)
for c in N.cells:
    if N.is_ff(c):
        n, b = N.reg(c)
        if n.startswith(pre): R[n[len(pre):]].append(b)
LANE = dict(m1=31, m_in=31, e4=5, s_in=5, a0=32, b0=32, x1=32, s2=160, c2=160, s3=64, c3=64, hi4=32, y5=32, q=8, q_wait=40,
            big7=9, small7=9, s8=40, c8=40, neg8=1, r9=29, b10=29, big8=9, big9=9, big10=9)
OUT = dict(par_n=4, bias=256, mult=248, shift=40, pool_n=12, pool_v1=1, pool_go=1, pool_go1=1, pool_81=11, pool_first1=1, pool_end1=1, pool_sum=24,
           qv=4, row=3, queue=1024, half=1, v=6, add=10, go_sum=1, sr_req=1, pw_valid=1, two=6, hi=6, row1=3, row2=3, row3=3, row4=3,
           bias1=32, zp5=8, lo5=8, hi5=8, lo5_z=9, hi5_z=9, rnd4=32, rnd_in=32, old_lo=32, old_hi=32, q_first=32)
# registers outside the lanes that go by the name of a port they drive
ALIAS = {"pool_x": "pool_sum", "go_pool": "pool_go", "old": "old_lo", "pw_data": "q_first"}
assert 4 * (sum(LANE.values()) + 2) + sum(OUT.values()) == 5565
got = collections.Counter(); left = collections.Counter()
for n, b in R.items():
    m = re.fullmatch(r"g_lane\[(\d)\]\.(?:(u_lane)\.)?(\w+)", n); k = m[3] if m else n
    k = "q" if m and m[2] and k == "pw_data" else ALIAS.get(k, k)     # q drives half of the port pw_data
    if m and k in LANE: got[f"lane{m[1]}.{k}"] += len(b)
    elif m and k in ("half_l", "wait_l"): got[f"lane{m[1]}.{k}"] += len(b)
    elif k in OUT: got[k] += len(b)
    elif m and k == "s8_d" and b == [39]: got[f"lane{m[1]}.small7"] += 1     # small7[8]: its net is also bit 39 of s8_d
    else: left[n] += len(b)
print("not assigned:", dict(left)); want = {f"lane{j}.{k}": w for j in range(4) for k, w in {**LANE, "half_l": 1, "wait_l": 1}.items()}; want.update(OUT)
print("register | RTL | netlist"); d = 0
for k, w in want.items():
    if got[k] != w and (not k.startswith("lane") or k.startswith("lane0") or got[k] != got["lane0" + k[5:]]):
        x = [b for n, b in R.items() if n.endswith("." + k.split(".")[-1]) and "g_lane[0]" in n]
        miss = sorted(set(range(w)) - set(x[0])) if x and k.startswith("lane0") else ""
        print(f"| {k} | {w} | {got[k]} | bits not there: {miss}")
print("total RTL 5565, netlist", sum(got.values()) + sum(left.values()))
for k in ("m1", "m_in", "e4", "s_in", "half_l", "wait_l"): print("copies", k, [got[f"lane{j}.{k}"] for j in range(4)], "=", sum(got[f"lane{j}.{k}"] for j in range(4)))
if T:
    B = collections.Counter(re.match(r"^(u_\w+?)\.", c)[1] if c.startswith("u_") else "top" for c in N.cells if N.is_ff(c)); print("blocks", dict(B), sum(B.values()))
    C = collections.Counter(n for n in (N.reg(c)[0] for c in N.cells if N.is_ff(c)) if n.startswith("u_ctrl.")); print("u_ctrl", dict(C))
