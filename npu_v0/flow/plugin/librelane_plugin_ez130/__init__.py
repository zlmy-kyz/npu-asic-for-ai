"""LibreLane plugin with three steps.

EZ130.ShareTies: fewer tie cells in front of the SRAM macros, see share_ties.tcl.

EZ130.AntennaMargin: antenna repair after detailed routing with a stricter limit, see antenna_margin.tcl.

EZ130.Synthesis = Yosys.Synthesis without the generic abc pass.

LibreLane's synthesis script runs a technology-independent `abc` (with dc2)
between gate-level techmap and the real mapping. It rewrites the parallel-prefix
carry network Yosys has just built into ripple carry (ISSUES_array_v1.md no. 11
and 14). There is no option to skip it, so this step runs the same script with
that one call taken out. The script itself is not copied: synthesize_ez130.py
patches the installed one at run time and stops if it does not find exactly the
code it expects.
SYNTH_GENERIC_ABC: true puts the pass back (before / after comparison only).
"""
import os
from decimal import Decimal
from typing import Optional
from librelane.config import Variable
from librelane.steps import Step
from librelane.steps.openroad import DetailedRouting, OpenROADStep
from librelane.steps.pyosys import Synthesis


@Step.factory.register()
class EZ130Synthesis(Synthesis):
    id = "EZ130.Synthesis"
    name = "Synthesis"
    config_vars = Synthesis.config_vars + [
        Variable("SYNTH_GENERIC_ABC", bool, "Run LibreLane's generic abc pass before technology mapping.", default=False),
        Variable("SYNTH_BOOTH_SKIP", Optional[str], "Yosys selection of multipliers that the booth pass leaves alone; unset: none."),
        Variable("SYNTH_KEEP_FFS", Optional[str], "Yosys selection of wires; the flip-flops that drive them are copies on purpose and are not merged. unset: none."),
    ]

    def get_script_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "synthesize_ez130.py")


@Step.factory.register()
class EZ130AntennaMargin(DetailedRouting):
    id = "EZ130.AntennaMargin"
    name = "Antenna Repair with Margin"
    config_vars = DetailedRouting.config_vars + [
        Variable("EZ_ANTENNA_LIMIT_MARGIN", Decimal, "How much stricter than the LEF the cumulative metal antenna limit is in this step.", default=5, units="%"),
    ]

    def get_script_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "antenna_margin.tcl")


@Step.factory.register()
class EZ130ShareTies(OpenROADStep):
    id = "EZ130.ShareTies"
    name = "Share Tie Cells of Macros"
    config_vars = OpenROADStep.config_vars + [
        Variable("EZ_TIE_SHARE", int, "Constant pins of one macro that share a tie cell.", default=8),
    ]

    def get_script_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "share_ties.tcl")


# EZ_DIAMOND_DPL=1 in the environment: LibreLane's detailed placement calls use OpenROAD's older
# "diamond search" legalizer. The default one (negotiation) takes a macro turned by 90 degrees for
# one that is not turned, so it treats a wide strip of free rows as blocked and never finishes
# (ISSUES_npu_v0.md). common/dpl.tcl is patched in a copy of the scripts folder made for this run;
# the installed files are not touched. Stops if it does not find exactly the call it expects.
if os.environ.get("EZ_DIAMOND_DPL") == "1":
    import shutil, tempfile
    from librelane.common import get_script_dir
    from librelane.steps.tclstep import TclStep

    _scripts = os.path.join(tempfile.mkdtemp(prefix="ez130_scripts_"), "scripts")
    shutil.copytree(get_script_dir(), _scripts)
    _dpl = os.path.join(_scripts, "openroad", "common", "dpl.tcl")
    _text = open(_dpl, encoding="utf8").read()
    _old = "log_cmd detailed_placement\\\n"
    assert _text.count(_old) == 1, "dpl.tcl has changed: detailed_placement call not found exactly once"
    open(_dpl, "w", encoding="utf8").write(_text.replace(_old, _old + "    -use_diamond_legalizer\\\n"))
    _prepare = TclStep.prepare_env

    def _prepare_env(self, env, state):
        env = _prepare(self, env, state)
        env["SCRIPTS_DIR"] = _scripts
        return env

    TclStep.prepare_env = _prepare_env
    print("[INFO] EZ130: detailed placement uses the diamond search legalizer")
