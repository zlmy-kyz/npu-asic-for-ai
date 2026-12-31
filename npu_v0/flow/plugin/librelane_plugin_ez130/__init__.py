"""LibreLane plugin with two steps.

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
from librelane.steps.openroad import DetailedRouting
from librelane.steps.pyosys import Synthesis


@Step.factory.register()
class EZ130Synthesis(Synthesis):
    id = "EZ130.Synthesis"
    name = "Synthesis"
    config_vars = Synthesis.config_vars + [
        Variable("SYNTH_GENERIC_ABC", bool, "Run LibreLane's generic abc pass before technology mapping.", default=False),
        Variable("SYNTH_BOOTH_SKIP", Optional[str], "Yosys selection of multipliers that the booth pass leaves alone; unset: none."),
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
