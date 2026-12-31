"""LibreLane's scripts/pyosys/synthesize.py with the generic abc pass removed."""
import hashlib, importlib.util, os, sys
import ys_common  # noqa: F401  (on PYTHONPATH, next to synthesize.py)

src = os.path.join(os.path.dirname(os.path.abspath(ys_common.__file__)), "synthesize.py")
text = open(src, encoding="utf8").read()
OLD = "    d.run_pass(*abc_pass)\n    d.run_pass(\"opt\", \"-fast\")  # MORE fast optimization\n"
NEW = "    if GENERIC_ABC:\n        d.run_pass(*abc_pass)\n    else:\n        ys.log(\"[INFO] EZ130.Synthesis: generic abc pass skipped\\n\")\n    d.run_pass(\"opt\", \"-fast\")  # MORE fast optimization\n"
assert text.count(OLD) == 1, "synthesize.py has changed: generic abc call not found exactly once"
# optional: cells the booth pass must leave alone (SYNTH_BOOTH_SKIP, a Yosys selection)
OLD_B = "        d.run_pass(\"booth\")\n"
NEW_B = "        if BOOTH_SKIP:\n            d.tee(\"select\", \"-list\", *BOOTH_SKIP.split(), o=os.path.join(report_dir, \"booth_skip.rpt\"))\n        d.run_pass(\"booth\", *([\"*\", *BOOTH_SKIP.split(), \"%d\"] if BOOTH_SKIP else []))\n"
assert text.count(OLD_B) == 1, "synthesize.py has changed: booth call not found exactly once"
# optional: flip-flops that are copies on purpose and must not be merged (SYNTH_KEEP_FFS, a Yosys
# selection of the wires they drive). opt_merge leaves cells with the attribute "keep" alone.
OLD_K = "    d.run_pass(\"rename\", \"-top\", config[\"DESIGN_NAME\"])\n"
NEW_K = OLD_K + "    if KEEP_FFS:\n        kept = [*KEEP_FFS.split(), \"%ci1:+[Q]\", \"t:$*dff*\", \"%i\"]\n        d.tee(\"select\", \"-list\", *kept, o=os.path.join(report_dir, \"keep_ffs.rpt\"))\n        d.run_pass(\"setattr\", \"-set\", \"keep\", \"1\", *kept)\n"
assert text.count(OLD_K) == 1, "synthesize.py has changed: rename call not found exactly once"
import json
cfg = json.load(open(sys.argv[sys.argv.index("--config-in") + 1], encoding="utf8"))
print(f"[INFO] EZ130.Synthesis: {src} sha256 {hashlib.sha256(text.encode()).hexdigest()}, generic abc {cfg['SYNTH_GENERIC_ABC']}")
exec(compile(text.replace(OLD, NEW).replace(OLD_B, NEW_B).replace(OLD_K, NEW_K), src, "exec"), {"__name__": "__main__", "__file__": src, "GENERIC_ABC": cfg["SYNTH_GENERIC_ABC"], "BOOTH_SKIP": cfg.get("SYNTH_BOOTH_SKIP"), "KEEP_FFS": cfg.get("SYNTH_KEEP_FFS")})
