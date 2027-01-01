"""LibreLane plugin with these steps.

EZ130.ClockRoot: a clock buffer next to the clock port, see clock_root.tcl.

EZ130.SplitClock: one copy of a clock trunk buffer per place that it feeds, see split_clock.tcl.

EZ130.ShareTies: fewer tie cells in front of the SRAM macros, see share_ties.tcl.

EZ130.GlobalRouting: the net order can be chosen by a seed.

EZ130.PostGRTRepair: every repair after global routing in one process, see post_grt_repair.tcl.

EZ130.ResizerTimingPostGRT, EZ130.RepairDesignPostGRT: LibreLane's steps of these names without rip-up iterations while
the repair itself is running, see class QuickUpdate (npu_r2).

EZ130.PostGRTRounds: the last part of EZ130.PostGRTRepair alone.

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
import glob
import os
from decimal import Decimal
from typing import List, Optional
from librelane.config import Variable
from librelane.steps import Step
from librelane.steps.openroad import CTS, DetailedPlacement, DetailedRouting, GlobalRouting, OpenROADStep, RepairDesignPostGRT, ResizerTimingPostGRT
from librelane.steps.pyosys import Synthesis


def merged(*steps):
    """the config variables of several steps, each name once"""
    return list({v.name: v for s in steps for v in s.config_vars}.values())


class PluginDir:
    def prepare_env(self, env, state):
        env = super().prepare_env(env, state)
        env["EZ_PLUGIN_DIR"] = os.path.dirname(os.path.abspath(__file__))
        return env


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
class EZ130AntennaMargin(PluginDir, DetailedRouting):
    id = "EZ130.AntennaMargin"
    name = "Antenna Repair with Margin"
    config_vars = merged(DetailedRouting, GlobalRouting, DetailedPlacement) + [
        Variable("EZ_ANTENNA_LIMIT_MARGIN", Decimal, "How much stricter than the LEF the cumulative metal antenna limit is in this step.", default=5, units="%"),
        Variable("EZ_ANTENNA_REPAIR_ITERS", int, "Rounds of diodes and rerouting at most.", default=4),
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


@Step.factory.register()
class EZ130ClockRoot(OpenROADStep):
    id = "EZ130.ClockRoot"
    name = "Buffer at the Clock Port"
    config_vars = CTS.config_vars + [
        Variable("EZ_CLOCK_ROOT_BUFFER", str, "Cell placed next to the clock port.", default="BUFX16"),
        Variable("EZ_CLOCK_ROOT_DISTANCE", Decimal, "Distance of this cell from the edge of the core area.", default=20, units="µm"),
    ]

    def get_script_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "clock_root.tcl")


@Step.factory.register()
class EZ130SplitClock(OpenROADStep):
    id = "EZ130.SplitClock"
    name = "One Clock Trunk Buffer per Place"
    config_vars = CTS.config_vars + [
        Variable("EZ_CLOCK_SPLIT_DISTANCE", Decimal, "Sinks of a clock trunk net nearer to each other than this stay on one buffer.", default=100, units="µm"),
        Variable("EZ_CLOCK_SPLIT_NETS", str, "Regular expression: the clock trunk nets to split.", default=r"^clknet_((2|4)_[0-9]+_0_clk_regs|1_[0-9]+__leaf_clk)(_m[0-9]+)?$"),
    ]

    def get_script_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "split_clock.tcl")


@Step.factory.register()
class EZ130GlobalRouting(GlobalRouting):
    """The installed script with a choice of the net order. In the crowded channel between two SRAM macros it is chance whether
    a clock trunk net gets the straight way; each seed is one try, judged by clock arrival. Capacity stays the same."""
    id = "EZ130.GlobalRouting"
    name = "Global Routing, Net Order by Seed"
    config_vars = GlobalRouting.config_vars + [
        Variable("EZ_GRT_SEED", int, "Seed that shuffles the order of the nets; 0 keeps OpenROAD's own order.", default=0),
    ]

    def get_script_path(self):
        text = open(super().get_script_path()).read()
        line = "source $::env(SCRIPTS_DIR)/openroad/common/grt.tcl\n"
        assert text.count(line) == 1, "LibreLane's script has changed"
        path = os.path.join(self.step_dir, "grt_seed.tcl")
        open(path, "w").write(text.replace(line, "if { $::env(EZ_GRT_SEED) != 0 } { log_cmd set_global_routing_random -seed $::env(EZ_GRT_SEED) }\n" + line))
        return path


class QuickUpdate:
    """The installed script with two lines added in front of the repair. After every buffer OpenROAD routes the changed nets
    again. If that leaves one overflowing edge it runs up to 50 rip-up iterations, and up to 30 times with more nets each time,
    for every buffer: npu_r1 spent 13 minutes on the first of 2432 hold endpoints (ISSUES_npu_v0.md). Here those updates only
    feed the wire estimate of the repair. Nothing is waived: the next step starts with a full global routing with the normal
    50 iterations, which puts both settings back and stops with an error if overflow is left."""
    repair = ""

    def get_script_path(self):
        text = open(super().get_script_path()).read()
        assert text.count(self.repair) == 1 and text.index(self.repair) > text.index("estimate_parasitics -global_routing"), "LibreLane's script has changed"
        path = os.path.join(self.step_dir, "quick_update.tcl")
        open(path, "w").write(text.replace(self.repair, "log_cmd grt::set_allow_congestion 1\nlog_cmd grt::set_congestion_iterations 0\n" + self.repair))
        return path


@Step.factory.register()
class EZ130ResizerTimingPostGRT(QuickUpdate, ResizerTimingPostGRT):
    id = "EZ130.ResizerTimingPostGRT"
    name = "Resizer Timing Optimizations (Post-Global Routing, Quick Updates)"
    repair = "# Resize\n"


@Step.factory.register()
class EZ130RepairDesignPostGRT(QuickUpdate, RepairDesignPostGRT):
    id = "EZ130.RepairDesignPostGRT"
    name = "Repair Design (Post-Global Routing, Quick Updates)"
    repair = "# Repair Design\n"


@Step.factory.register()
class EZ130PostGRTRepair(PluginDir, RepairDesignPostGRT):
    id = "EZ130.PostGRTRepair"
    name = "Repairs after Global Routing in One Process"
    config_vars = merged(RepairDesignPostGRT, ResizerTimingPostGRT, EZ130GlobalRouting) + [
        Variable("EZ_REPAIR_ROUNDS_ONLY", bool, "Only look and repair what is left, for a layout that has been through the repair before.", default=False),
    ]

    def get_script_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "post_grt_repair.tcl")


@Step.factory.register()
class EZ130PostGRTRounds(EZ130PostGRTRepair):
    """Only the legal places, a new global routing, the rounds of looking and repairing, and the antennas."""
    id = "EZ130.PostGRTRounds"
    name = "Last Repairs after Global Routing"

    def prepare_env(self, env, state):
        env = super().prepare_env(env, state)
        env["EZ_REPAIR_ROUNDS_ONLY"] = "1"
        return env


class RouteBase:
    """EZ_ROUTE_BASE: the step of this run in which the global router counted its tracks for the last time."""
    def prepare_env(self, env, state):
        env = super().prepare_env(env, state)
        base = sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(self.step_dir)), "*-ez130-postgrtrounds")))
        assert base, "no EZ130.PostGRTRounds in this run"
        env["EZ_ROUTE_BASE"] = base[-1]
        return env


@Step.factory.register()
class EZ130ShortenDetours(RouteBase, PluginDir, OpenROADStep):
    """A new route, by itself and without overflow, for each net that still takes a detour. Nothing else changes."""
    id = "EZ130.ShortenDetours"
    name = "Shorten Detours"

    def get_script_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "shorten_detours.tcl")

    def prepare_env(self, env, state):
        env = super().prepare_env(env, state)
        env["EZ_SHORTEN_NETS"] = ""
        return env


@Step.factory.register()
class EZ130ShortenNets(RouteBase, PluginDir, OpenROADStep):
    """The same for the nets named in EZ_SHORTEN_NETS only."""
    id = "EZ130.ShortenNets"
    name = "Shorten Named Nets"
    config_vars = merged(OpenROADStep) + [Variable("EZ_SHORTEN_NETS", List[str], "Nets that get a new, shorter route.")]

    def get_script_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "shorten_detours.tcl")


@Step.factory.register()
class EZ130SramBuffers(RouteBase, EZ130PostGRTRepair):
    """A buffer beside each SRAM input pin that is above its slew limit or close to it. No other route changes."""
    id = "EZ130.SramBuffers"
    name = "Buffers at SRAM Inputs"

    def get_script_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "sram_buffers.tcl")


# LibreLane's common/dpl.tcl and common/grt.tcl have no option for the two things below, so they are patched in a copy of the
# scripts folder made for this run; the installed files are not touched. Stops if it does not find exactly the line it expects.
# EZ_DIAMOND_DPL=1: detailed placement uses OpenROAD's older "diamond search" legalizer. The default one (negotiation) takes a
#   macro turned by 90 degrees for one that is not turned, so it treats a wide strip of free rows as blocked and never finishes
#   (ISSUES_npu_v0.md).
# EZ_GRT_ARGS="...": more arguments for every global_route.
_patches = []
if os.environ.get("EZ_DIAMOND_DPL") == "1":
    _patches.append(("dpl.tcl", "log_cmd detailed_placement\\\n", "    -use_diamond_legalizer\\\n"))
if os.environ.get("EZ_GRT_ARGS"):
    _patches.append(("grt.tcl", "append_if_flag arg_list GRT_ALLOW_CONGESTION -allow_congestion\n", f"lappend arg_list {os.environ['EZ_GRT_ARGS']}\n"))
if _patches:
    import shutil, tempfile
    from librelane.common import get_script_dir
    from librelane.steps.tclstep import TclStep

    _scripts = os.path.join(tempfile.mkdtemp(prefix="ez130_scripts_"), "scripts")
    shutil.copytree(get_script_dir(), _scripts)
    for _name, _old, _new in _patches:
        _path = os.path.join(_scripts, "openroad", "common", _name)
        _text = open(_path, encoding="utf8").read()
        assert _text.count(_old) == 1, f"{_name} has changed: the line to patch was not found exactly once"
        open(_path, "w", encoding="utf8").write(_text.replace(_old, _old + _new))
        print(f"[INFO] EZ130: {_name} with {_new.strip()}")
    _prepare = TclStep.prepare_env

    def _prepare_env(self, env, state):
        env = _prepare(self, env, state)
        env["SCRIPTS_DIR"] = _scripts
        return env

    TclStep.prepare_env = _prepare_env
