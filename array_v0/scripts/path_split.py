"""Worst setup / hold slack split into register-to-register paths and paths
from the rst_n input port, per corner, from LibreLane's post-PnR STA.

Register-to-register: the "Reg to Reg Paths" column of the step's summary.rpt.
rst_n: the first path in <corner>/max.rpt (setup) / min.rpt (hold) whose
start point is rst_n; the report lists only the worst paths, so if none of
them starts at rst_n the value is given as ">= <slack of the last listed path>".
Also prints the worst path's start -> end (register names from the final netlist).

usage: path_split.py <run dir> [--json out.json]
"""
import glob, json, os, re, sys


def nlq(nl):
    q = {}
    for name, body in re.findall(r"sky130_fd_sc_hd__\w*df\w*\s+(\S+)\s*\((.*?)\);", nl, re.S):
        m = re.search(r"\.Q\(([^()]*?)\)", body)
        if m: q[name.lstrip("\\")] = m.group(1).strip().lstrip("\\")
    return q


def blocks(rpt):
    out = []
    for b in open(rpt).read().split("Startpoint: ")[1:]:
        sp = b.split()[0]
        ep = re.search(r"Endpoint: (\S+)", b).group(1)
        sl = float(re.search(r"([-\d.]+)\s+slack", b).group(1))
        out.append((sl, sp, ep))
    return out


def summary(rpt):
    rows = {}
    for line in open(rpt):
        c = [x.strip() for x in line.split("│")]
        if len(c) > 12 and re.match(r"\w+_\w+_\w+C_\w+", c[1]):
            rows[c[1]] = {"hold_all": float(c[2]), "hold_r2r": float(c[3]),
                          "setup_all": float(c[7]), "setup_r2r": float(c[8])}
    return rows


def main():
    run = sys.argv[1]
    sta = sorted(glob.glob(os.path.join(run, "*-openroad-stapostpnr")))[-1]
    q = nlq(open(glob.glob(os.path.join(run, "final", "nl", "*.nl.v"))[0]).read())
    s = summary(os.path.join(sta, "summary.rpt"))
    res = {}
    for cor, v in s.items():
        r = dict(v)
        for kind, f in (("setup", "max.rpt"), ("hold", "min.rpt")):
            bl = blocks(os.path.join(sta, cor, f))
            rs = [b for b in bl if b[1] == "rst_n"]
            r[f"{kind}_rst_n"] = rs[0][0] if rs else (f">= {bl[-1][0]}" if bl else None)
            if bl:
                r[f"{kind}_worst_path"] = f"{q.get(bl[0][1], bl[0][1])} -> {q.get(bl[0][2], bl[0][2])}"
        res[cor] = r
    if "--json" in sys.argv:
        json.dump(res, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=1)
    for cor, r in res.items():
        print(cor, {k: v for k, v in r.items()})


if __name__ == "__main__":
    main()
