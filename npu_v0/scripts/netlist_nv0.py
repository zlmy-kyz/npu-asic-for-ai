"""Shared helpers for the synth1 scripts: the flat netlist of one LibreLane run.

After "deferred_flatten" the instance names keep the hierarchy they were
synthesised in (u_pp.g_lane[0].u_lane._0123_), so every cell belongs to exactly
one block and areas can be split without estimating.
"""
import glob, gzip, json, os, re

PDK = "/foss/pdks/ihp-sg13g2/libs.ref"
SRAM = "RM_IHPSG13_1P_1024x64_c2_bm_bist"


def cell_areas():
    t = gzip.open(f"{PDK}/ez130_8t/lib/ez130_8t_ss_1p08v_125c.lib.gz", "rt").read()
    a = {}
    for m in re.finditer(r'^\s*cell\s*\(\s*"?(\w+)"?\s*\)\s*\{', t, re.M):
        a[m.group(1)] = float(re.compile(r"\barea\s*:\s*([\d.]+)").search(t, m.end()).group(1))
    s = gzip.open(f"{PDK}/sg13g2_sram/lib/{SRAM}_slow_1p08V_125C.lib.gz", "rt").read()
    a[SRAM] = float(re.search(r"\barea\s*:\s*([\d.]+)", s).group(1))
    return a


class Netlist:
    def __init__(self, run):
        self.syn = glob.glob(f"{run}/06-*-synthesis")[0]
        j = glob.glob(f"{self.syn}/*.nl.v.json")[0]
        self.verilog = j[:-5]
        d = json.load(open(j)); self.top = os.path.basename(self.verilog)[:-5]
        self.mod = d["modules"][self.top]; self.cells = self.mod["cells"]
        # names of a net bit; the shortest hierarchical register name is not always unique, keep all
        self.names = {}
        for n, v in self.mod["netnames"].items():
            for i, b in enumerate(v["bits"]):
                if isinstance(b, int): self.names.setdefault(b, []).append((n, i + v.get("offset", 0), len(v["bits"])))

    def is_ff(self, c): return self.cells[c]["type"].startswith("DFF")
    def is_mem(self, c): return self.cells[c]["type"] == SRAM

    def reg(self, c):
        """(owner path + register name, bit) of a flip-flop. The owner is taken from the
        instance name; the name itself can be an alias (a port the register drives)."""
        q = self.cells[c]["connections"]["Q"][0]; own = re.sub(r"_\d+_$", "", c)
        cand = [x for x in self.names.get(q, []) if not re.search(r"(^|\.)_\d+_$", x[0])] or self.names[q]
        n, i, w = min(cand, key=lambda x: (not x[0].startswith(own), "." in x[0][len(own):], len(x[0]), x[0]))
        m = re.match(r"^(.*)\[(\d+)\]$", n)          # netlists have one net per bit: name[bit]
        n, i = (m.group(1), int(m.group(2))) if m and w == 1 else (n, i)
        return own + (n[len(own):] if n.startswith(own) else n.rsplit(".", 1)[-1]), i
