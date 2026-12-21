"""Fit wire capacitance per micron per metal layer from a routed LibreLane run.

Method (same as the one the spec v0.3 LAYERS_RC table was fitted with):
for every routed net, the DEF gives its length on each metal layer and the
SPEF (OpenRCX, per parasitic corner) gives its total capacitance; then a
least-squares fit  C_net = sum_layer L_net,layer * c_layer  per corner.
Nets shorter than 20 um are left out (their capacitance is mostly vias/pins).

usage: rc_fit.py <run dir> [spec cap table as JSON] -> prints a table and writes
       <run dir>/rc_fit.json
"""
import glob, json, os, re, sys

import numpy as np

LAYERS = ["met1", "met2", "met3", "met4", "met5"]
# spec v0.3 table, pF/um
SPEC = {"min": [0.000161, 0.000136, 0.000167, 0.000167, 0.000247],
        "nom": [0.000182, 0.000151, 0.000187, 0.000178, 0.000260],
        "max": [0.000197, 0.000173, 0.000199, 0.000184, 0.000276]}
DEFAULT_MET2 = 0.0000778  # LibreLane sky130 default (tech LEF, met2), approx


def def_lengths(path):
    out, dbu, net, on = {}, 1000, None, False
    for line in open(path):
        if line.startswith("UNITS DISTANCE MICRONS"):
            dbu = int(line.split()[3])
        if line.startswith("NETS "):
            on = True; continue
        if line.startswith("END NETS"):
            break
        if not on:
            continue
        m = re.match(r"\s*- (\S+)", line)
        if m:
            net = m.group(1).replace("\\", ""); out[net] = [0.0] * len(LAYERS)
        m = re.match(r"\s*(?:\+ ROUTED|NEW) (\w+)(.*)", line)
        if not m or m.group(1) not in LAYERS or net is None:
            continue
        pts = re.findall(r"\( (\S+) (\S+)(?: \S+)? \)", m.group(2))
        if len(pts) < 2:
            continue
        x0, y0 = int(pts[0][0]), int(pts[0][1])
        for x, y in pts[1:]:
            x1 = x0 if x == "*" else int(x); y1 = y0 if y == "*" else int(y)
            out[net][LAYERS.index(m.group(1))] += (abs(x1 - x0) + abs(y1 - y0)) / dbu
            x0, y0 = x1, y1
    return out


def spef_caps(path):
    names, caps, scale = {}, {}, 1.0
    for line in open(path):
        if line.startswith("*C_UNIT"):
            v, u = line.split()[1:3]
            scale = float(v) * {"PF": 1.0, "FF": 1e-3}[u.upper()]   # -> pF
        elif line.startswith("*D_NET"):
            _, n, c = line.split()[:3]
            caps[names.get(n, n).replace("\\", "")] = float(c) * scale
        elif line[:1] == "*" and line[1:2].isdigit():
            p = line.split()
            if len(p) == 2:
                names[p[0]] = p[1]
    return caps


def main():
    run = sys.argv[1]
    d = sorted(glob.glob(os.path.join(run, "*-openroad-detailedrouting", "*.def")))[-1]
    L = def_lengths(d)
    tot = np.sum(list(L.values()), axis=0)
    res = {"def": d, "length_mm": dict(zip(LAYERS, (tot / 1000).round(1).tolist())), "fit": {}}
    print("routed length (mm): " + ", ".join(f"{l} {t / 1000:.0f}" for l, t in zip(LAYERS, tot)))
    for c in ("min", "nom", "max"):
        sp = glob.glob(os.path.join(run, "*-openroad-rcx", c, "*.spef"))[0]
        cap = spef_caps(sp)
        keys = [k for k in cap if k in L and sum(L[k]) > 20]
        a = np.array([L[k] for k in keys]); y = np.array([cap[k] for k in keys])
        x, *_ = np.linalg.lstsq(a, y, rcond=None)
        err = np.abs(a @ x - y) / y
        # how well the spec table predicts the same nets
        es = np.abs(a @ np.array(SPEC[c]) - y) / y
        avg = y.sum() / a.sum()
        res["fit"][c] = {"nets": len(keys), "cap_pF_per_um": dict(zip(LAYERS, x.round(7).tolist())),
                         "median_err_fit": float(np.median(err)), "median_err_spec": float(np.median(es)),
                         "avg_pF_per_um": float(avg),
                         "total_wire_cap_pF_fit_over_spec": float((a @ x).sum() / (a @ np.array(SPEC[c])).sum())}
        print(f"{c}: {len(keys)} nets, average {avg * 1000:.3f} fF/um, fit median error {np.median(err) * 100:.1f}%, "
              f"spec table median error {np.median(es) * 100:.1f}%, total C spec/actual {(a @ np.array(SPEC[c])).sum() / y.sum():.3f}")
        for l, v, s in zip(LAYERS, x, SPEC[c]):
            print(f"   {l}: fit {v * 1000:.4f} fF/um   spec {s * 1000:.4f}   ratio {v / s:.2f}")
    json.dump(res, open(os.path.join(run, "rc_fit.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
