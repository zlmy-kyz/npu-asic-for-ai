"""LibreLane plugin: EZ130.Synthesis = Yosys.Synthesis without the generic abc pass.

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
from librelane.config import Variable
from librelane.steps import Step
from librelane.steps.pyosys import Synthesis


@Step.factory.register()
class EZ130Synthesis(Synthesis):
    id = "EZ130.Synthesis"
    name = "Synthesis"
    config_vars = Synthesis.config_vars + [
        Variable("SYNTH_GENERIC_ABC", bool, "Run LibreLane's generic abc pass before technology mapping.", default=False),
    ]

    def get_script_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "synthesize_ez130.py")
