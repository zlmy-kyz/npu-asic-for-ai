#!/usr/bin/env python3
"""Run one PDK KLayout rule deck on a layout and count the violations.

usage: klayout_deck.py <deck> <layout.gds> <out dir> [--top npu_top] [--threads 2]
decks: main      the main deck, all rule tables
       maximal   the "maximal" rule set (run_drc.py runs it as "extra rules")
       antenna   antenna deck (via antenna_run.drc, which adds an end mark)
       antenna_m, antenna_v   the same deck in two runs, for less memory (method from the user's SoC,
                 62_antenna.sh): m = gate, contact and metal ratios, v = via ratios. Only the ratios a
                 part does not use are not computed; rule_coverage.py proves that every rule ran
       wide      the wide-line spacing rules again, for two wide lines (wide_space.drc)
       density   density deck (needs the filled layout)
Recommended rules are on (no_recommended=false) and count like the others (spec v1.1).
Writes <out>/<deck>.lyrdb, <deck>.log and <deck>.json:
  {"count": N or null, "complete": true/false, "rules": {rule: n}, ...}
count is null, and the exit code 2, unless KLayout exited with 0 AND the log has
the deck's end mark AND the report could be read. Exit code 1: violations.
"""
import argparse, collections, hashlib, json, os, re, shutil, subprocess, sys, time
import xml.etree.ElementTree as ET

T = "/foss/pdks/ihp-sg13g2/libs.tech/klayout"
D = T + "/tech/drc"
HERE = os.path.dirname(os.path.abspath(__file__))
DECK = {
    "main": (D + "/ihp-sg13g2.drc", ["no_recommended=false"], r"DRC run for tables 'main' completed in"),
    "maximal": (D + "/rule_decks/sg13g2_maximal.drc", ["no_recommended=false"], r"maximum ruleSet completed in"),
    "antenna": (HERE + "/antenna_run.drc", [], r"antenna deck completed in full"),
    "antenna_m": ("split", ["part=m"], r"antenna part m completed in full"),
    "antenna_v": ("split", ["part=v"], r"antenna part v completed in full"),
    "wide": (HERE + "/wide_space.drc", [], r"^wide-line spacing completed"),
    "density": (D + "/rule_decks/density.drc", [], r"density table completed in"),
}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def split_antenna(out, deck):
    t = open(D + "/rule_decks/antenna.drc").read()
    for x, y in (("  # Compute ratio and store in hash\n", "  if var != $part\n    previous = layer\n    next\n  end\n  # Compute ratio and store in hash\n"),
                 ("\nsteps.each_with_index do |step, idx|\n", "\n($part == 'm' ? steps : []).each_with_index do |step, idx|\n"),
                 ("\nvia_steps.each_with_index do |step, idx|\n", "\n($part == 'v' ? via_steps : []).each_with_index do |step, idx|\n")):
        assert t.count(x) == 1, x
        t = t.replace(x, y)
    p = f"{out}/{deck}.drc"; open(p, "w").write(t + "\nlogger.info('antenna part ' + $part + ' completed in full')\n")
    shutil.copy(D + "/rule_decks/layers_def.drc", out); return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("deck", choices=DECK); ap.add_argument("gds"); ap.add_argument("out")
    ap.add_argument("--top", default="npu_top"); ap.add_argument("--threads", default="2")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    out = os.path.abspath(a.out); b = os.path.join(out, a.deck)
    for e in (".lyrdb", ".log", ".json"):
        if os.path.exists(b + e): os.remove(b + e)
    script, extra, mark = DECK[a.deck]
    if script == "split": script = split_antenna(out, a.deck)
    cmd = ["klayout", "-b", "-zz", "-r", script]
    for d in [f"input={os.path.abspath(a.gds)}", f"topcell={a.top}", f"report={b}.lyrdb", f"threads={a.threads}",
              "run_mode=deep", f"drc_json_default={D}/rule_decks/sg13g2_tech_default.json",
              f"drc_json={T}/python/sg13g2_pycell_lib/sg13g2_tech_mod.json"] + extra:
        cmd += ["-rd", d]
    s = time.time()
    with open(b + ".log", "w") as lg:
        print(f"# {' '.join(cmd)}\n# input sha256 {sha(a.gds)}", file=lg, flush=True)
        rc = subprocess.call(cmd, stdout=lg, stderr=subprocess.STDOUT)
    log = open(b + ".log", errors="replace").read()
    r = {"deck": a.deck, "gds": os.path.basename(a.gds), "sha256": sha(a.gds), "klayout_exit": rc,
         "end_mark": bool(re.search(mark, log, re.M)), "seconds": round(time.time() - s), "count": None}
    rules = collections.Counter(); cats = 0; names = []
    try:
        root = ET.parse(b + ".lyrdb").getroot()
        names = [c.find("name").text for c in root.find("categories").findall("category")]; cats = len(names)
        for i in root.iter("item"): rules[i.find("category").text.strip("'")] += 1
        ok = True
    except Exception as e:
        ok = False; r["report_error"] = str(e)
    r["complete"] = ok and rc == 0 and r["end_mark"]
    r["categories"] = cats
    r["rule_names"] = names
    r["rules"] = dict(rules)
    if r["complete"]: r["count"] = sum(rules.values())
    json.dump(r, open(b + ".json", "w"), indent=1)
    print(a.deck, "count", r["count"], "complete", r["complete"], "categories", cats, f"{r['seconds']}s", dict(rules))
    return 2 if not r["complete"] else (1 if r["count"] else 0)


if __name__ == "__main__":
    sys.exit(main())
