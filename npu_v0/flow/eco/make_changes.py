#!/usr/bin/env python3
"""usage: make_changes.py [jumpers.json]      writes eco/changes.json, the list that apply.py works off
Vias and buffers are written down here by hand, the jumpers come from plan_jumpers.py. Places are in nm."""
import json, os, sys
H = os.path.dirname(os.path.abspath(__file__)); M1, M2 = "Metal1", "Metal2"
via = lambda n, p: {"net": n, "del": [["via", M1, p, "Via1_XY_so"]], "add": [["via", M1, p, "Via1_YY_so", None]]}
seg = lambda l, a, c: ["seg", l, a, c, None, None, None]
W = "u_buf.g_act\\[2\\].u_ram.wdata\\[49\\]"
j = {"half": 355,
     # a via whose Metal1 is too near to a wire: the same via turned by 90 degrees
     "vias": [via("net115121", [966210, 1130640]), via("net117321", [1067430, 969360]), via("net118026", [1189230, 1386000])],
     # the two buffers with too slow an output at the SRAM pins: one size up, in the free place around them
     "cells": [{"inst": "place60088", "from": "BUFX6", "to": "BUFX8", "was": [877380, 1720320], "at": [876540, 1720320], "drives": "g_act[0] A_DIN[22]", "wires": [
                   {"net": "net60088", "del": [["via", M1, [878010, 1722420], "Via1_XY_so"]], "add": [["via", M1, [878010, 1722540], "Via1_XY_so", None], seg(M2, [878010, 1722420], [878010, 1722540])]}]},
               {"inst": "place62638", "from": "BUFX6", "to": "BUFX8", "was": [950880, 396480], "at": [949620, 396480], "drives": "g_act[2] A_DIN[49]", "wires": [
                   {"net": W, "del": [["via", M1, [951090, 398580], "Via1_YYS_so"], ["seg", M2, [951090, 398580], [951090, 401520]], ["seg", M2, [948570, 401520], [951090, 401520]]],
                    "add": [["via", M1, [950040, 398160], "Via1_YYS_so", None], seg(M2, [950040, 398160], [950040, 401520]), seg(M2, [948570, 401520], [950040, 401520])]}]}],
     "jumpers": json.load(open(sys.argv[1]))["jumpers"] if len(sys.argv) > 1 else []}
t = json.dumps(j, indent=1); open(H + "/changes.json", "w").write(t)
