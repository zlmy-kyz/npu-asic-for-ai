#!/usr/bin/env python3
"""Count latch and clock-gate cells in a gate netlist. LibreLane's
design__inferred_latch__count comes from the linter's LATCH warnings only and
stays 0 for an explicit always_latch. usage: latch_cells.py NETLIST..."""
import re, sys


def latch_cells(path):
    t = open(path).read(); assert "module pe_array" in t, path
    return len(re.findall(r"^\s*(?:LAT\w+|CGT?S?X\w+|\\?\$_DLATCH\w*)\s+\S+\s*\(", t, re.M))


if __name__ == "__main__":
    for f in sys.argv[1:]: print(f, latch_cells(f))
