"""Diagnosis only: dump the hold slack of every flip-flop D pin as P&R estimates it."""
import os
from librelane.steps import Step
from librelane.steps.openroad import ResizerTimingPostGRT


@Step.factory.register()
class HoldDump(ResizerTimingPostGRT):
    id = "Diag.HoldDump"
    name = "Hold Dump"

    def get_script_path(self):
        return os.environ.get("DIAG_TCL", "/runs/diag/est.tcl")
