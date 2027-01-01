#!/usr/bin/env python3
"""mutants.py DIR [WORD] : does step 2 notice errors? DIR: folder made by run.sh. Each error is
put into a copy of it, one at a time; the random programs must fail with the second master on.
First they run without an error, as they are in DIR, and must pass, or nothing counts.
They also run with it off, to see what the tests of the SoC would have found before.
Exit code 0: all found. JOBS = copies at a time (4), N = programs (100)."""
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

C, A = "rtl/core/core.sv", "rtl/soc/mem_arb.sv"
NM_R = "assign nm_r   = !ld1 && !sbh_go && nr_r && !(nr_v && nice_mem_rsp_valid && !nice_mem_rsp_ready);"
M = [  # what, file, old, new
    ("channel does not wait for a load", C, NM_R, NM_R.replace("!ld1 && ", "")),
    ("channel does not wait for the store buffer", C, NM_R, NM_R.replace("!sbh_go && ", "")),
    ("read although the answer has no place, one on the way", C, NM_R, NM_R[:NM_R.index(" && !(nr_v")] + ";"),
    ("read although the answer has no place, both full", C, NM_R, NM_R.replace("nr_r && ", "")),
    ("write of the channel or a store goes to the address of a load", C, "assign dm_we[b] = mo_we[b] & {4{!ld1}};", "assign dm_we[b] = mo_we[b];"),
    ("address of the channel one request late", C, "sbh_gn ? mo_s.a[RAM_AW-1:2] : nm_n.a;", "sbh_gn ? mo_s.a[RAM_AW-1:2] : nm.a;"),
    ("data of the channel one request late", C, "sbh_gn ? mo_s.d : nm_n.d;", "sbh_gn ? mo_s.d : nm.d;"),
    ("byte mask of the channel ignored", C, "sbh_gn ? mo_s.m : nm_n.m;", "sbh_gn ? mo_s.m : 4'hF;"),
    ("a write gets an answer", C, "nr_v <= nm_go && nm.rd;", "nr_v <= nm_go;"),
    ("store buffer and channel: wrong one first", C, "assign mo_an = sbh_gn ?", "assign mo_an = sbh_gn && !nm_vn ?"),
    ("arbiter: changes hands with reads under way", A, "&& !nice_mem_req_valid && fly == '0", "&& !nice_mem_req_valid"),
    ("arbiter: answers of the Sobel go to both", A, "assign a_rsp_valid = own  && ", "assign a_rsp_valid = "),
    ("arbiter: the one without the channel is told ready", A, "assign c_req_ready = !own && ", "assign c_req_ready = "),
    ("arbiter: counts writes as reads under way", A, "go && nice_mem_req_read}", "go}"),
    ("arbiter: data of the wrong one", A, "nice_mem_req_wdata = own ? a_req_wdata : c_req_wdata;", "nice_mem_req_wdata = c_req_wdata;"),
]
root = os.path.abspath(sys.argv[1])
N = os.environ.get("N", "100")


def one(m):
    what, f, old, new = m                   # f None: no error
    t = tempfile.mkdtemp(prefix="s2mut_")
    try:
        for x in ("rtl", "sim", "model", "scripts", "tools"):
            shutil.copytree(os.path.join(root, x), os.path.join(t, x))
        if f:
            p = os.path.join(t, f)
            s = open(p, encoding="utf-8").read()
            open(p, "w", encoding="utf-8").write(s.replace(old, new))
        r = subprocess.run(["bash", "sim/build.sh", "3"], cwd=t, capture_output=True, text=True)
        if r.returncode:
            return what, None, None, r.stdout[-300:] + r.stderr[-300:]
        res, why = [], ""
        for seed in ("5", None):
            env = {k: v for k, v in os.environ.items() if k not in ("S2_SEED", "S2_STAT")}
            if seed:
                env["S2_SEED"] = seed
            r = subprocess.run([sys.executable, "scripts/random_test.py", "-n", N, "--seed", "700000"], cwd=t, env=env, capture_output=True, text=True)
            res.append(r.returncode != 0)
            if seed and r.returncode:
                why = next((x.strip() for x in r.stdout.splitlines() if x.startswith("周期")), r.stdout[:100].replace("\n", " "))
        return what, res[0], res[1], why
    finally:
        shutil.rmtree(t, ignore_errors=True)


for what, f, old, new in M:
    n = open(os.path.join(root, f), encoding="utf-8").read().count(old)
    assert n == 1 and old != new, (what, n)
if len(sys.argv) > 2:
    M = [m for m in M if sys.argv[2] in m[0]]
_, on, off, why = one(("without an error", None, None, None))
print("%-6s without an error" % ("ok" if on is False and off is False else "BAD"), flush=True)
if on is not False or off is not False:
    print(why)
    print("the programs fail without an error, so they prove nothing: FAILED")
    sys.exit(2)
missed = 0
with ThreadPoolExecutor(int(os.environ.get("JOBS", 4))) as ex:
    for what, on, off, why in ex.map(one, M):
        missed += on is not True
        print("%-6s %-62s without the second master: %-7s %s" % ("BUILD?" if on is None else "found" if on else "MISSED", what, "found" if off else "missed", why[:110]), flush=True)
print("%d errors, %d not found" % (len(M), missed))
sys.exit(missed != 0)
