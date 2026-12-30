#!/usr/bin/env python3
"""Counter-examples of step 0: break one thing, run the same tool the sign-off
runs, put its raw result into a copy of the clean report directory and let
judge_v1.py decide. A case passes only if the judge reports the expected item.

usage (in the container): run_neg.py <run tag> [case ...]     (no case: list)
Work files: runs/<tag>/neg/<case>/   kept: ../reports/neg/<case>/ (NEG_DIR=neg_n8 for the N = 8 run)
"""
import glob, hashlib, json, os, re, shutil, subprocess, sys, time
F = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); A = os.path.dirname(F)
tag = sys.argv[1]; R = f"{F}/runs/{tag}"; S = R + "/signoff"; GOOD = f"{A}/reports/{tag}"
G = S + "/pe_array.filled.gds"; DEF = f"{R}/final/def/pe_array.def"; PNL = f"{R}/final/pnl/pe_array.pnl.v"
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
K = F + "/checks"
OR = "/foss/tools/openroad-librelane/bin/openroad"


class Case:
    def __init__(s, name):
        s.name = name; s.w = f"{R}/neg/{name}"; shutil.rmtree(s.w, ignore_errors=True); os.makedirs(s.w)
        s.rep = s.w + "/report"; shutil.copytree(GOOD, s.rep); s.note = []; s.keep = []
    def sh(s, cmd, log, env=None, timeout=None):
        with open(f"{s.w}/{log}", "w") as h:
            h.write("$ " + (cmd if isinstance(cmd, str) else " ".join(cmd)) + "\n"); h.flush()
            try: rc = subprocess.call(cmd, shell=isinstance(cmd, str), stdout=h, stderr=subprocess.STDOUT, env=dict(os.environ, **(env or {})), timeout=timeout)
            except subprocess.TimeoutExpired: rc = 124
        s.keep.append(log); return rc
    def gds(s, kind, src=None):
        o = f"{s.w}/{kind}.gds"; q = subprocess.run([sys.executable, F + "/neg/make_gds.py", kind, src or G, DEF, o], capture_output=True, text=True)
        if q.returncode: raise SystemExit(f"{s.name}: {q.stdout}{q.stderr}")
        s.note.append(q.stdout.strip())
        j = json.load(open(s.rep + "/fill_diff.json")); j["filled_sha256"] = sha(o); json.dump(j, open(s.rep + "/fill_diff.json", "w")); return o
    def put(s, name, j): json.dump(j, open(f"{s.rep}/{name}", "w"), indent=1)
    def metrics(s, m, pat):
        """take the metrics that match pat from a re-run step, as the flow would"""
        j = json.load(open(s.rep + "/metrics.json")); n = {k: v for k, v in m.items() if re.search(pat, k)}
        assert n, f"{s.name}: the step wrote no metric like {pat}"; j.update(n); s.put("metrics.json", j)
        s.note.append("指标：" + ", ".join(f"{k}={v}" for k, v in sorted(n.items()) if v)[:300])
    def step(s, glb, cfg=None, state=None, log="step.log", src=None):
        d = src or sorted(glob.glob(f"{R}/{glb}"))[-1]; c = json.load(open(d + "/config.json")); c.update(cfg or {})
        st = json.load(open(d + "/state_in.json"))
        for k, v in (state or {}).items(): st[k] = v
        json.dump(c, open(s.w + "/cfg.json", "w")); json.dump(st, open(s.w + "/state_in.json", "w")); o = s.w + "/out"
        # same tool versions as the flow: its wrapper puts openroad-librelane first
        rc = s.sh(["python3", "-m", "librelane.steps", "run", "-c", s.w + "/cfg.json", "-i", s.w + "/state_in.json", "-o", o], log, env={"PATH": os.path.dirname(OR) + ":" + os.environ["PATH"]})
        p = o + "/state_out.json"; return rc, (json.load(open(p))["metrics"] if os.path.exists(p) else {})
    def sta(s, *args):
        rc = s.sh([sys.executable, A + "/scripts/sta_signoff.py", R, s.w + "/sta", *args], "sta.txt")
        shutil.copy(s.w + "/sta/sta_signoff.json", s.rep + "/sta_signoff.json")
        for d in glob.glob(s.w + "/sta/*_*/"):      # the judge also reads the worst-path reports
            for k in ("setup", "hold"): shutil.copy(f"{d}/{k}_worst.rpt", f"{s.rep}/sta/{os.path.basename(d[:-1])}/")
        return rc


def drc(deck):
    def f(c, kind):
        g = c.gds(kind); c.sh(["python3", K + "/klayout_deck.py", deck, g, c.w + "/drc", "--threads", "2"], "klayout.txt")
        shutil.copy(f"{c.w}/drc/{deck}.json", f"{c.rep}/drc_{deck}.json"); c.keep.append(f"drc/{deck}.json")
    return f
def lvs(c, kind):
    g = c.gds(kind); c.sh(["bash", K + "/lvs.sh", g, PNL, c.w + "/lvs"], "lvs.txt")
    j = json.load(open(c.w + "/lvs/lvs_result.json")); j["sha256"] = sha(g); c.put("lvs.json", j); c.keep.append("lvs/lvs.rpt")
def magic(c, kind):
    """the flow's own Magic DRC step (on the layout before fill), with the broken GDS"""
    d = sorted(glob.glob(R + "/*-magic-drc"))[-1]; g = json.load(open(d + "/state_in.json"))["gds"]; o = f"{c.w}/{kind}.gds"
    q = subprocess.run([sys.executable, F + "/neg/make_gds.py", kind, g, DEF, o], capture_output=True, text=True); assert not q.returncode, q.stderr; c.note.append(q.stdout.strip())
    rc, m = c.step("*-magic-drc", state={"gds": o}); c.metrics(m, "^magic__drc_error__count$")

SDC = lambda: sorted(glob.glob(R + "/*-openroad-stapostpnr/nom_tt_1p20v_25c/resolved.sdc"))[-1]
def sdc(c, pat, rep, note, count=1):
    t = open(SDC()).read(); n, k = re.subn(pat, rep, t, count=count, flags=re.M)
    assert k, f"{c.name}: {pat} not in the SDC"; open(c.w + "/broken.sdc", "w").write(n); c.note.append(f"SDC：{note}（{k} 处）"); c.sta("--sdc", c.w + "/broken.sdc")
def spef(c, edit, extra_dirs=("min", "nom", "max")):
    """copy the three SPEFs through edit(text) -> text"""
    for p in extra_dirs:
        s = glob.glob(f"{R}/final/spef/{p}*/*.spef")[0]; d = f"{c.w}/spef/{p}"; os.makedirs(d); open(d + "/pe_array.spef", "w").write(edit(open(s).read(), p))
    return c.w + "/spef"
def nets(t):
    m = dict((b, a) for a, b in re.findall(r"^(\*\d+) (\S+)$", t[t.index("*NAME_MAP"):t.index("*D_NET")], re.M)); return m
def dnet(t, nid): return re.search(r"^\*D_NET " + re.escape(nid) + r" .*?^\*END$", t, re.M | re.S)
def addcap(t, nid, pf):
    """add pf (pF) as one more ground capacitor on the net's last capacitance node"""
    m = dnet(t, nid); b = m[0]; caps = re.findall(r"^(\d+) (\S+) ([\d.eE+-]+)$", b[b.index("*CAP"):b.index("*RES")], re.M); i, node, v = caps[-1]
    n = b.replace(f"{i} {node} {v}", f"{i} {node} {float(v)+pf:.6f}", 1)
    h = re.match(r"\*D_NET (\S+) (\S+)", n); n = n.replace(h[0], f"*D_NET {h[1]} {float(h[2])+pf:.6f}", 1)
    return t[:m.start()] + n + t[m.end():]
def leaf_clk(t):
    """a clock net that ends on flip-flop clock pins"""
    N = {v: k for k, v in nets(t).items()}
    for nid, name in N.items():
        if re.search(r"clknet_leaf_\d+_clk$", name) and dnet(t, nid): return nid, name
    sys.exit("no leaf clock net")
def data_net(t):
    for name, nid in nets(t).items():
        if re.fullmatch(r"_\d+_", name) and dnet(t, nid): return nid, name

def c_setup(c): sdc(c, r"(create_clock.*-period )10(?:\.0+)?", r"\g<1>3.0", "时钟周期 10 → 3 ns")
def c_hold(c): sdc(c, r"set_clock_uncertainty (?:-hold )?0?\.(?:25|10)0*(?= )", "set_clock_uncertainty 0.90", "时钟不确定度（v1.3 起只改 hold）→ 0.90 ns", 0)
def c_unc_hold(c): sdc(c, r"^set_clock_uncertainty -hold 0?\.10* clk", "set_clock_uncertainty -hold 0.2500 clk", "hold 不确定度 0.10 → 0.25 ns（落回旧的约束）")
def c_unc_setup(c): sdc(c, r"^set_clock_uncertainty -setup 0?\.250* clk", "set_clock_uncertainty -setup 0.1000 clk", "setup 不确定度 0.25 → 0.10 ns")
def c_unc_none(c): sdc(c, r"^set_clock_uncertainty -hold .*\n", "", "删掉 hold 不确定度，报告里没有这一行")
def c_unc_file(c): os.remove(c.rep + "/sta/max_tt_1p20v_25c/hold_worst.rpt"); c.note.append("少一个 corner 的 hold 最差路径报告")
def c_uncon(c): sdc(c, r"^set_output_delay .*\n", "", "删掉一个输出口的 set_output_delay")
def c_noin(c): sdc(c, r"^set_input_delay .*\n", "", "删掉一个输入口的 set_input_delay")
def c_skew(c):
    d = spef(c, lambda t, p: addcap(t, leaf_clk(t)[0], 3.0)); c.note.append(f"SPEF：时钟末级线 {leaf_clk(open(glob.glob(d + '/nom/*')[0]).read())[1]} 多加 3 pF"); c.sta("--spef-dir", d)
def c_slew(c):
    d = spef(c, lambda t, p: addcap(t, data_net(t)[0], 1.0)); c.note.append(f"SPEF：信号线 {data_net(open(glob.glob(d + '/nom/*')[0]).read())[1]} 多加 1 pF"); c.sta("--spef-dir", d)
def c_corner(c):
    d = spef(c, lambda t, p: t, ("min", "nom")); c.note.append("max 寄生的 SPEF 不给，9 个 corner 只剩 6 个"); c.sta("--spef-dir", d)
def c_unann(c):
    rm = []
    def e(t, p):
        nid, n = data_net(t); m = dnet(t, nid); rm.append(n); return t[:m.start()] + t[m.end():]
    d = spef(c, e); c.note.append(f"SPEF：删掉内部信号线 {rm[0]} 的整段寄生")
    c.sta("--spef-dir", d)
    rc, m = c.step("*-openroad-stapostpnr", state={"spef": {k: f"{d}/{k.split('_')[0]}/pe_array.spef" for k in json.load(open(sorted(glob.glob(R + '/*-openroad-stapostpnr'))[-1] + '/state_in.json'))["spef"]}})
    c.metrics(m, "unannotated_net")
def c_xor(c):
    g = glob.glob(R + "/final/klayout_gds/*.gds")[0]; q = f"{c.w}/xor.gds"; r = subprocess.run([sys.executable, F + "/neg/make_gds.py", "xor", g, DEF, q], capture_output=True, text=True); c.note.append("KLayout 的 GDS：" + r.stdout.strip())
    rc, m = c.step("*-klayout-xor", state={"klayout_gds": q}); c.metrics(m, "xor_difference")
def c_fill(c):
    g = c.gds("xor"); c.sh(["python3", K + "/fill_diff.py", glob.glob(R + "/final/gds/*.gds")[0], g, c.rep + "/fill_diff.json"], "fill_diff.txt")
    for f in ("drc_main", "drc_maximal", "drc_density", "drc_antenna", "lvs"):
        j = json.load(open(f"{c.rep}/{f}.json")); j["sha256"] = sha(g); c.put(f + ".json", j)
def c_stale(c):
    c.gds("xor"); c.note.append("DRC、LVS 的结果仍是改动前那份 GDS 的（sha256 对不上）")
def c_rules(c):
    a = S + "/drc/antenna.json"; c.note.append("故意不跑 maximal 规则")
    c.sh(["python3", K + "/rule_coverage.py", c.rep + "/rules.json", c.w + "/r.md", S + "/drc/main.json", a, a, S + "/drc/density.json", S + "/ref"], "coverage.txt")
def c_routedrc(c):
    c.note.append("详细布线只做 1 轮优化就停"); rc, m = c.step("*-openroad-detailedrouting", cfg={"DRT_OPT_ITERS": 1, "DRT_ANTENNA_REPAIR_ITERS": 0}); c.metrics(m, "^route__drc_errors$")
def c_rant(c):
    """a long Metal3 detour on an input net (no diffusion on it, no diode), then the flow's antenna check"""
    d = sorted(glob.glob(R + "/*-openroad-checkantennas-1"))[-1]; st = json.load(open(d + "/state_in.json")); t = open(DEF).read()
    ant = set(re.findall(r"- (\S+) ANTENNA\d ", t)); sec = t[t.index("\nNETS "):t.index("END NETS")]
    for b in re.split(r"\n\s*- ", sec)[1:]:
        n = b.split()[0]; con = re.findall(r"\(\s*(\S+)\s+\S+\s*\)", b.split("+ ROUTED")[0]); m = re.search(r"Metal3 \( (\d+) (\d+) ", b)
        if con[0] == "PIN" and n.startswith("in_") and len(con) == 2 and con[1] not in ant and m: break
    else: raise SystemExit("no input net")
    x, y = int(m[1]), int(m[2]); y0 = min(y, 200000); s = [f"NEW Metal3 ( {x} {y} ) ( * {y0} )"]
    for k in range(4): s += [f"NEW Metal3 ( {x} {y0+k*840} ) ( {x+200000} * )", f"NEW Metal3 ( {x+200000*(1-k%2)} {y0+k*840} ) ( * {y0+(k+1)*840} )"]
    nb = b.rstrip().rstrip(";") + "\n      " + "\n      ".join(s) + " ;\n"
    open(c.w + "/broken.def", "w").write(t.replace(b, nb, 1)); L = "/foss/pdks/ihp-sg13g2/libs.ref/ez130_8t/lef/"
    open(c.w + "/edit.tcl", "w").write(f"read_lef {L}ez130_sg13g2_tech.lef\nread_lef {L}ez130_8t.lef\nread_def {c.w}/broken.def\nwrite_db {c.w}/broken.odb\nexit\n"); c.sh([OR, "-exit", "-no_splash", c.w + "/edit.tcl"], "edit.log")
    c.note.append(f"输入线 {n} 多绕约 800 um 的 Metal3，没有二极管"); rc, m = c.step("", src=d, state={"odb": c.w + "/broken.odb"}); c.metrics(m, "^route__antenna_violation__count$")
def c_pdn(c):
    import librelane
    t = open(os.path.dirname(librelane.__file__) + "/scripts/openroad/common/pdn_cfg.tcl").read()
    n, k = re.subn(r"add_pdn_connect \\\n\s+-grid stdcell_grid \\\n\s+-layers \"\$::env\(PDN_RAIL_LAYER\) \$::env\(PDN_VERTICAL_LAYER\)\"", "# connection between rails and straps removed", t); assert k == 1
    open(c.w + "/pdn.tcl", "w").write(n); c.note.append("电源网里去掉标准单元电源轨和竖条之间的过孔")
    rc, m = c.step("*-openroad-generatepdn", cfg={"PDN_CFG": c.w + "/pdn.tcl"}); c.metrics(m, "power_grid_violation__count$")
def c_pdnfinal(c):
    c.sh(["bash", K + "/power_grid.sh", glob.glob(R + "/final/odb/*.odb")[0], c.w + "/pg", "break"], "power_grid.txt"); c.note.append("最终版图里删掉一条 VPWR 电源轨上的全部过孔")
    shutil.copy(c.w + "/pg/power_grid.json", c.rep + "/power_grid.json")
def odbedit(c, tcl, src):
    open(c.w + "/edit.tcl", "w").write(f"read_db {src}\nset block [ord::get_db_block]\n{tcl}\nwrite_db {c.w}/broken.odb\nwrite_def {c.w}/broken.def\nexit\n"); c.sh([OR, "-exit", "-no_splash", c.w + "/edit.tcl"], "edit.log")
    n = [l[5:] for l in open(c.w + "/edit.log") if l.startswith("NOTE ")]; assert n, c.name; c.note.append(n[0].strip())
def c_pin(c):
    d = sorted(glob.glob(R + "/*-odb-reportdisconnectedpins"))[-1]; st = json.load(open(d + "/state_in.json"))
    odbedit(c, 'foreach i [$block getInsts] { if {[string match NAND2* [[$i getMaster] getName]]} { set t [$i findITerm A]; puts "NOTE 断开 [$i getName]（[[$i getMaster] getName]）的输入脚 A，原来接 [[$t getNet] getName]"; $t disconnect; break } }', st["odb"])
    rc, m = c.step("*-odb-reportdisconnectedpins", state={"odb": c.w + "/broken.odb"}); c.metrics(m, "disconnected_pin")
def c_overlap(c):
    d = sorted(glob.glob(R + "/*-magic-spiceextraction"))[-1]; st = json.load(open(d + "/state_in.json"))
    odbedit(c, 'set l {}\nforeach i [$block getInsts] { if {[string match NAND2* [[$i getMaster] getName]]} { set i0 $i; break } }\nset b [$i0 getBBox]; $i0 setPlacementStatus PLACED; $i0 setOrigin [expr [lindex [$i0 getOrigin] 0]+240] [lindex [$i0 getOrigin] 1]; puts "NOTE 单元 [$i0 getName]（[[$i0 getMaster] getName]）右移 0.24 um，压在右边的单元上"', st["odb"])
    rc, m = c.step("*-magic-spiceextraction", state={"def": c.w + "/broken.def"}); c.metrics(m, "illegal_overlap")
sys.path.insert(0, A + "/scripts"); from latch_cells import latch_cells
def syn(kind, note, pat):
    def f(c):
        """real flow run up to the synthesis checkers, on a broken copy of the RTL"""
        r = c.w + "/rtl"; shutil.copytree(A + "/../array_v0/rtl", r); p = r + "/drain_ctrl.sv"; t = open(p).read()
        old = "assign start = dly[2*N-1];"; assert t.count(old) == 1; open(p, "w").write(t.replace(old, NEG[kind][0])); c.note.append(note)
        cfg = json.load(open(f"{F}/{tag}.json")); cfg["VERILOG_FILES"] = [f"{r}/{os.path.basename(x)}" for x in cfg["VERILOG_FILES"]]; cfg["RUN_LINTER"] = kind in ("latch_lint", "undriven")
        if NEG[kind][1]: open(c.w + "/map.v", "w").write(NEG[kind][1]); cfg["SYNTH_TRISTATE_MAP" if kind == "unmapped" else "SYNTH_LATCH_MAP"] = c.w + "/map.v"
        cfg["IO_PIN_ORDER_CFG"] = F + "/pin_order_n2.cfg"
        cf = f"{F}/neg_{kind}.tmp.json"; json.dump(cfg, open(cf, "w")); t2 = f"neg_{kind}"; shutil.rmtree(f"{F}/runs/{t2}", ignore_errors=True)
        rc = c.sh(["bash", F + "/run.sh", t2, "--to", "Checker.NetlistAssignStatements"], "flow.txt", env={"CFG": cf}); os.remove(cf)
        shutil.copy(f"{F}/logs/{t2}.log", c.w + "/flow.log"); c.keep.append("flow.log"); shutil.copy(f"{F}/logs/{t2}.exit", c.rep + "/exit"); c.note.append(f"LibreLane 退出码 {rc}")
        st = sorted(glob.glob(f"{F}/runs/{t2}/*-yosys-synthesis/state_out.json")) or sorted(glob.glob(f"{F}/runs/{t2}/*-verilator-lint/state_out.json"))
        nl = glob.glob(f"{F}/runs/{t2}/*-yosys-synthesis/pe_array.nl.v"); s = json.load(open(c.rep + "/sources.json"))
        s["latch_cells"] = latch_cells(nl[0]) if nl else None; c.put("sources.json", s); c.note.append(f"网表里的 latch 单元 {s['latch_cells']} 个" if nl else "没有产出网表")
        if st: c.metrics(json.load(open(st[0]))["metrics"], pat)
        else:      # the flow died in synthesis: these numbers do not exist
            j = json.load(open(c.rep + "/metrics.json")); c.put("metrics.json", {k: v for k, v in j.items() if not re.search(pat, k)})
    return f
# kind: (RTL that replaces "assign start = dly[2*N-1];", latch map)
MAP = "module \\$_DLATCH_P_ (input E, input D, output Q);\n  %s\nendmodule\n"
NEG = {
    "latch_lint": ("logic x; always @* if (last_i) x = dly[2*N-1]; assign start = x;", None),
    "latch": ("logic x; always_latch if (last_i) x = dly[2*N-1]; assign start = x;", None),
    "latch_mapped": ("logic x; always_latch if (last_i) x = dly[2*N-1]; assign start = x;", MAP % "LATQX1 t (.CK(E), .D(D), .Q(Q));"),
    "unmapped": ("logic x; assign x = last_i ? dly[2*N-1] : 1'bz; assign start = x;", "// no rule for $_TBUF_ here\n"),
    "undriven": ("logic x; assign start = dly[2*N-1] & x;", None),
    "loop": ("logic x, y; assign x = y ^ dly[2*N-1]; assign y = x & last_i; assign start = x;", None),
}
def c_kill(c):
    c.note.append("KLayout 主规则跑到一半被杀掉（timeout）"); c.sh(["python3", F + "/neg/killed_deck.py", G, c.w + "/drc"], "killed.txt"); shutil.copy(c.w + "/drc/main.json", c.rep + "/drc_main.json"); c.keep.append("drc/main.json")
def c_noexit(c): os.remove(c.rep + "/exit"); c.note.append("删掉退出码文件")
def c_nomet(c):
    j = json.load(open(c.rep + "/metrics.json")); k = "design__xor_difference__count"; j.pop(k); c.put("metrics.json", j); c.note.append(f"指标文件里没有 {k}（XOR 没跑）")

PAT = "inferred_latch|instance_unmapped|check_error|lint_(warning|error)"
# case: (function, items the judge must report)
CASES = {
    "short": (lambda c: lvs(c, "short"), ["LVS"]), "open": (lambda c: lvs(c, "open"), ["LVS"]), "rail_open": (lambda c: lvs(c, "rail_open"), ["LVS"]),
    "spacing": (lambda c: drc("main")(c, "spacing"), ["KLayout DRC 主规则（含推荐规则）"]), "spacing_magic": (lambda c: magic(c, "spacing"), ["Magic DRC"]),
    "recommended": (lambda c: drc("main")(c, "recommended"), ["KLayout DRC 主规则（含推荐规则）"]), "wide_both": (lambda c: drc("wide")(c, "wide_both"), ["KLayout 宽线间距补查"]), "maximal": (lambda c: drc("maximal")(c, "maximal"), ["KLayout DRC maximal（含推荐规则）"]),
    "density": (lambda c: drc("density")(c, "density"), ["密度"]), "antenna": (lambda c: drc("antenna")(c, "antenna"), ["天线（KLayout）"]),
    "antenna_router": (c_rant, ["天线（布线工具）"]), "xor": (c_xor, ["两份 GDS 的 XOR"]), "fill_changed": (c_fill, ["填充前后除填充层外的差别"]),
    "stale_gds": (c_stale, ["LVS", "密度", "天线（KLayout）"]), "rule_missing": (c_rules, ["没跑到的 KLayout 规则"]),
    "setup": (c_setup, ["setup 最差"]), "hold": (c_hold, ["hold 最差"]), "unc_hold": (c_unc_hold, ["hold 实际扣的不确定度"]), "unc_setup": (c_unc_setup, ["setup 实际扣的不确定度"]),
    "unc_missing": (c_unc_none, ["hold 实际扣的不确定度"]), "unc_no_report": (c_unc_file, ["hold 实际扣的不确定度"]), "unconstrained": (c_uncon, ["没有约束的端点"]), "no_input_delay": (c_noin, ["没有输入延迟的输入口"]),
    "skew": (c_skew, ["skew 最差"]), "slew_cap": (c_slew, ["max slew（数据 1.0 / 时钟 0.60 ns）", "max cap（单元库上限）"]), "unannotated": (c_unann, ["没有寄生参数的线"]),
    "route_drc": (c_routedrc, ["布线 DRC"]), "pdn": (c_pdn, ["电源网断开（LibreLane）"]), "pdn_final": (c_pdnfinal, ["电源网断开（最终版图）"]),
    "pin": (c_pin, ["关键脚悬空"]), "overlap": (c_overlap, ["非法重叠"]),
    "latch": (syn("latch", "drain_ctrl.sv 里加一个 latch", PAT), ["latch", "LibreLane 退出码"]),
    "latch_lint": (syn("latch_lint", "drain_ctrl.sv 里用 always @* 漏写 else，推断出 latch（开 lint）", PAT), ["latch"]),
    "latch_mapped": (syn("latch_mapped", "同上，但给 latch 配了映射，综合能做完", PAT), ["latch"]),
    "unmapped": (syn("unmapped", "drain_ctrl.sv 里加一个三态门，映射文件里没有它，留下没映射的 $_TBUF_", PAT), ["没映射的单元", "LibreLane 退出码"]),
    "undriven": (syn("undriven", "drain_ctrl.sv 里用一根没有驱动的线（开 lint）", PAT), ["lint 警告和错误（含没有驱动的线）"]),
    "loop": (syn("loop", "drain_ctrl.sv 里接出一个组合逻辑环", PAT), ["综合检查错误", "LibreLane 退出码"]),
    "miss_corner": (c_corner, ["setup 最差", "hold 最差", "skew 最差"]), "miss_kill": (c_kill, ["KLayout DRC 主规则（含推荐规则）"]),
    "miss_exit": (c_noexit, ["LibreLane 退出码"]), "miss_metric": (c_nomet, ["两份 GDS 的 XOR"]),
}


def main():
    if len(sys.argv) < 3: print("\n".join(CASES)); return
    names = list(CASES) if sys.argv[2:] == ["all"] else sys.argv[2:]; bad = 0
    for n in names:
        t = time.time(); f, want = CASES[n]; c = Case(n); f(c)
        v = c.w + "/verdict.json"; subprocess.run([sys.executable, A + "/scripts/judge_v1.py", c.rep, "--json", v, "--quiet"], stdout=subprocess.DEVNULL)
        j = json.load(open(v)); fails = j["fail_reasons"]; ref = json.load(open(GOOD + "/verdict.json"))["fail_reasons"]
        old = {i["item"]: i["value"] for i in json.load(open(GOOD + "/verdict.json"))["items"]}; new = {i["item"]: (i["value"], i["detail"]) for i in j["items"]}
        # caught: every wanted item fails now; if it failed before as well, its number must have grown
        ok = all(w in fails and (w not in ref or (new[w][0] or 0) > (old[w] or 0) or new[w][0] is None) for w in want)
        d = f"{A}/reports/{os.environ.get('NEG_DIR', 'neg')}/{n}"; shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
        r = {"case": n, "changed": c.note, "expected": want, "caught": ok, "also_failed": [x for x in fails if x not in want and x not in ref],
             "values": {w: {"clean": old.get(w), "broken": new[w][0], "detail": new[w][1]} for w in want}, "seconds": round(time.time() - t)}
        json.dump(r, open(d + "/result.json", "w"), indent=1, ensure_ascii=False)
        for k in dict.fromkeys(c.keep):
            p = f"{c.w}/{k}"
            if os.path.exists(p):
                x = open(p, errors="replace").read(); open(f"{d}/{k.replace('/', '_')}", "w").write(x if len(x) < 60000 else x[:30000] + "\n... (cut) ...\n" + x[-30000:])
        print("CAUGHT" if ok else "MISSED", n, json.dumps(r["values"], ensure_ascii=False)[:400], "|", "; ".join(c.note)[:300], f"{r['seconds']}s", flush=True); bad += not ok
    sys.exit(1 if bad else 0)
if __name__ == "__main__": main()
