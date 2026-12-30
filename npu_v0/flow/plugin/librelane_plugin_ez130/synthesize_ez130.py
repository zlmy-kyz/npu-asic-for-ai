"""LibreLane's scripts/pyosys/synthesize.py with the generic abc pass removed."""
import hashlib, importlib.util, os, sys
import ys_common  # noqa: F401  (on PYTHONPATH, next to synthesize.py)

src = os.path.join(os.path.dirname(os.path.abspath(ys_common.__file__)), "synthesize.py")
text = open(src, encoding="utf8").read()
OLD = "    d.run_pass(*abc_pass)\n    d.run_pass(\"opt\", \"-fast\")  # MORE fast optimization\n"
NEW = "    if GENERIC_ABC:\n        d.run_pass(*abc_pass)\n    else:\n        ys.log(\"[INFO] EZ130.Synthesis: generic abc pass skipped\\n\")\n    d.run_pass(\"opt\", \"-fast\")  # MORE fast optimization\n"
assert text.count(OLD) == 1, "synthesize.py has changed: generic abc call not found exactly once"
import json
cfg = json.load(open(sys.argv[sys.argv.index("--config-in") + 1], encoding="utf8"))
print(f"[INFO] EZ130.Synthesis: {src} sha256 {hashlib.sha256(text.encode()).hexdigest()}, generic abc {cfg['SYNTH_GENERIC_ABC']}")
exec(compile(text.replace(OLD, NEW), src, "exec"), {"__name__": "__main__", "__file__": src, "GENERIC_ABC": cfg["SYNTH_GENERIC_ABC"]})
