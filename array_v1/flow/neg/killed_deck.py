#!/usr/bin/env python3
"""Counter-example for missing data: start the main deck like the sign-off does
and kill KLayout after 8 seconds. usage: killed_deck.py GDS OUT_DIR"""
import os, subprocess, sys, threading, time
h = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
p = subprocess.Popen([sys.executable, h + "/checks/klayout_deck.py", "main", sys.argv[1], sys.argv[2], "--threads", "1"])
time.sleep(8); print("kill:", subprocess.call(["pkill", "-9", "-P", str(p.pid)])); print("klayout_deck.py exit code", p.wait())
