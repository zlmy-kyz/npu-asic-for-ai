#!/usr/bin/env python3
"""Counter-examples of the sign-off definition v0.3: break one thing, run the same tool the sign-off runs, put its raw
result into a copy of the clean report directory and let judge_npu.py decide. A case passes only if the judge reports the
expected item(s). From array_v1/flow/neg/run_neg.py.

usage (in the container): run_neg.py <run tag> [case ...]     (no case: list)
Work files: runs/<tag>/neg/<case>/   kept: ../reports/signoff1/neg/<case>.json
STA cases run only the corners named in the case; the other corners keep the clean result.
"""
import glob, hashlib, json, os, re, shutil, subprocess, sys
F = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); A = os.path.dirname(F); K = F + "/checks"
tag = sys.argv[1]; R = f"{F}/runs/{tag}"; S = R + "/signoff"; GOOD = f"{A}/reports/signoff1/{tag}"; KEEP = f"{A}/reports/signoff1/neg"
G = S + "/npu_top.filled.gds"; M = "RM_IHPSG13_1P_1024x64_c2_bm_bist"; PG = f"/foss/pdks/ihp-sg13g2/libs.ref/sg13g2_sram/gds/{M}.gds"
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
one = lambda pat: sorted(glob.glob(pat))[-1]
NL = lambda: one(R + "/final/nl/*.nl.v"); PNL = lambda: one(R + "/final/pnl/*.pnl.v"); SDC = lambda: one(R + "/*-openroad-stapostpnr/nom_tt_1p20v_25c/resolved.sdc")
MAC = "u_buf.g_act[2].u_ram.u_macro"; FF = "nom_ff_1p32v_m40c"; SS = "max_ss_1p08v_125c"; TT = "nom_tt_1p20v_25c"


class Case:
    def __init__(s, name):
        s.name = name; s.w = f"{R}/neg/{name}"; shutil.rmtree(s.w, ignore_errors=True); os.makedirs(s.w); s.rep = s.w + "/report"; shutil.copytree(GOOD, s.rep); s.note = []
    def sh(s, cmd, log):
        with open(f"{s.w}/{log}", "w") as h: return subprocess.call(cmd, stdout=h, stderr=subprocess.STDOUT)
    def rd(s, f): return json.load(open(f"{s.rep}/{f}"))
    def put(s, f, j): json.dump(j, open(f"{s.rep}/{f}", "w"), indent=1)
    def sta(s, corners, *args):
        s.sh([sys.executable, A + "/scripts/sta_signoff.py", R, s.w + "/sta", "--corners", corners, "--par", "3", *args], "sta.txt")
        n = json.load(open(s.w + "/sta/sta_signoff.json")); g = s.rd("sta_signoff.json"); g["corners"].update(n["corners"]); g["in_netlist"] = n["in_netlist"]; s.put("sta_signoff.json", g)
        for c in corners.split(","):
            for f in glob.glob(f"{s.w}/sta/{c}/*_*.rpt"): shutil.copy(f, f"{s.rep}/sta/{c}/")
            for k in ("setup", "hold"):
                for t in ("ff", "sram"):
                    if not os.path.exists(f"{s.w}/sta/{c}/{k}_{t}.rpt"): os.remove(f"{s.rep}/sta/{c}/{k}_{t}.rpt")
        return n["corners"]
    def newgds(s, g):
        """the other layout checks count as run on this layout, so that only the broken one can fail"""
        h = sha(g); j = s.rd("fill_diff.json"); j["filled_sha256"] = h; s.put("fill_diff.json", j)
        for f in [os.path.basename(x) for x in glob.glob(s.rep + "/drc_*.json")] + ["lvs.json", "macro_gds.json"]: j = s.rd(f); j["sha256"] = h; s.put(f, j)


def sdc(c, corners, pat, rep, note):
    t = open(SDC()).read(); n, k = re.subn(pat, rep, t, flags=re.M); assert k, pat
    open(c.w + "/broken.sdc", "w").write(n); c.note.append(f"SDC：{note}（{k} 处）"); return c.sta(corners, "--sdc", c.w + "/broken.sdc")
def extra(c, corners, tcl, note):
    open(c.w + "/extra.tcl", "w").write(tcl); c.note.append(note); return c.sta(corners, "--extra", c.w + "/extra.tcl")
def inst(t, name):
    m = re.search(r"^\s*" + M + r"\s+\\" + re.escape(name) + r"\s+\(.*?\);", t, re.M | re.S); return m
def netlist(c, corners, edit, note):
    t = open(NL()).read(); m = inst(t, MAC); n = edit(m[0], t); assert n != m[0]
    t = t[:m.start()] + n + t[m.end():]; f = c.w + "/broken.nl.v"; open(f, "w").write(t); c.note.append("网表：" + note); return c.sta(corners, "--nl", f)
PIN = lambda b, p: re.search(r"\." + p + r"\((.*?)\)", b, re.S)
# extra capacitance on a net: through the SPEF, as in array v1
def spef(c, corner, net, pf):
    p = corner.split("_")[0]; s = (glob.glob(f"{R}/final/spef/{p}*/*.spef"))[0]; t = open(s).read(); d = f"{c.w}/spef/{p}"; os.makedirs(d, exist_ok=True)
    nm = t[t.index("*NAME_MAP"):t.index("*D_NET")]; esc = lambda x: x.replace("\\", ""); nid = next((a for a, b in re.findall(r"^(\*\d+) (\S+)$", nm, re.M) if esc(b) == esc(net)), None); assert nid, net
    m = re.search(r"^\*D_NET " + re.escape(nid) + r" .*?^\*END$", t, re.M | re.S); b = m[0]; i, node, v = re.findall(r"^(\d+) (\S+) ([\d.eE+-]+)$", b[b.index("*CAP"):b.index("*RES")], re.M)[-1]
    n = b.replace(f"{i} {node} {v}", f"{i} {node} {float(v)+pf:.6f}", 1); h = re.match(r"\*D_NET (\S+) (\S+)", n); n = n.replace(h[0], f"*D_NET {h[1]} {float(h[2])+pf:.6f}", 1)
    open(d + "/npu_top.spef", "w").write(t[:m.start()] + n + t[m.end():]); return c.w + "/spef"
def netof(pin): return PIN(inst(open(NL()).read(), MAC)[0], pin)[1].strip().replace("\\", "").strip()
def bus(pin, k):
    b = PIN(inst(open(NL()).read(), MAC)[0], pin)[1].strip(); return [x.strip().replace("\\", "") for x in b.strip("{}").split(",")][::-1][k]
def slew_at(c, corner, pin):
    """slew of one pin as the sign-off STA of this case sees it"""
    f = f"{c.w}/sta/{corner}/drv.rpt"; m = re.search(r"^" + re.escape(pin) + r"\s+(\S+)\s+(\S+)", open(f).read().replace("\\", ""), re.M); return m and (float(m[1]), float(m[2]))
def sweep(c, corner, net, pfs, test, note):
    """the smallest extra capacitance that reaches the wanted range"""
    for pf in pfs:
        r = c.sta(corner, "--spef-dir", spef(c, corner, net, pf))[corner]; v = test(r)
        if v: c.note.append(f"SPEF（{corner}）：{net} 多加 {pf} pF，{note} {v}"); return
        shutil.rmtree(c.rep); shutil.copytree(GOOD, c.rep)
    raise SystemExit(f"{c.name}: range not reached")


def c_lib_none(c): c.note.append(f"{FF} 不读 SRAM 的库"); c.sta(FF, "--sram-lib", FF + "=none")
def c_lib_typ(c): c.note.append(f"{FF} 换成典型的 SRAM 库"); c.sta(FF, "--sram-lib", FF + "=typ")
def c_unc_hold(c): sdc(c, FF, r"^set_clock_uncertainty -hold 0\.15\S* (\[get_pins .*)$", r"set_clock_uncertainty -hold 0.1000 \1", "A_CLK 的 hold 不确定度 0.15 → 0.10")
def c_unc_setup(c): sdc(c, SS, r"^set_clock_uncertainty -setup \S+ \[get_pins .*\n", "", "A_CLK 的 setup 不确定度不写")
def c_sram_slew(c):
    pin = f"{MAC}/A_ADDR[3]"; sweep(c, FF, bus("A_ADDR", 3), (0.5, 0.7, 0.9, 1.1, 1.4, 1.8, 2.3), lambda r: (lambda s: s if s and 0.38 < s[1] < 0.59 and s[0] < 0.4 or s and 0.38 < s[0] < 0.59 else None)(slew_at(c, FF, pin)), pin + "（上限，翻转）")
def c_sram_cap(c): sweep(c, TT, bus("A_DOUT", 5), (0.5, 1, 2, 4, 8), lambda r: r["cap_vio"] and f"{r['cap_vio']} 条 max cap", "A_DOUT[5]")
def c_clk_slew(c):
    n = netof("A_CLK"); sweep(c, SS, n, (0.2, 0.3, 0.4, 0.5, 0.65, 0.8, 1.0), lambda r: r["clock_slew_vio"] and 0.60 < r["clock_slew_worst"][0] < 1.0 and f"{r['clock_slew_worst']}，工具自己的计数 {r['slew_vio']}", "时钟脚")
def c_late(c): extra(c, SS, f"""set p [get_pins {{{MAC}/A_CLK}}]; set d [get_pins -of_objects [get_nets -of_objects $p] -filter "direction==output"]
set_annotated_delay -net -from $d -to $p 0.62
""", f"{MAC}/A_CLK 前面那根线的延迟写成 0.62 ns")
def c_cut_clk(c): netlist(c, TT, lambda b, t: b.replace(PIN(b, "A_CLK")[0], ".A_CLK()", 1), f"断开 {MAC}/A_CLK")
def c_bist(c): netlist(c, TT, lambda b, t: b.replace(PIN(b, "A_BIST_MEN")[0], f".A_BIST_MEN({PIN(b, 'A_MEN')[1]})", 1), f"{MAC}/A_BIST_MEN 改接 A_MEN 的信号")
def c_pulse(c): sdc(c, SS, r"^(create_clock -name clk -period \S+)", r"\1 -waveform {0.0000 0.2000}", "时钟高电平 0.2 ns")
def c_less(c): netlist(c, TT, lambda b, t: "\n", f"删掉 {MAC}")
def c_to_ff(c): netlist(c, TT, lambda b, t: f"\n DFFQX1 \\{MAC}  (.D({PIN(b, 'A_MEN')[1]}), .CK({PIN(b, 'A_CLK')[1]}));\n", f"{MAC} 换成一个触发器")


def gds(kind, src, dst):
    """broken layouts; returns the note"""
    import klayout.db as kdb
    L = kdb.Layout(); L.read(src); T = L.cell("npu_top"); D = lambda *v: kdb.Box(*[int(round(x / L.dbu)) for x in v]); I = [i for i in T.each_inst() if i.cell.name.startswith("RM_")]; i = I[2]; C = i.cell; tr = i.trans
    if kind == "moved":        # one shape of one cell inside the macro moved by one grid step
        k = L.find_layer(10, 0); cs = [C] + [L.cell(j) for j in C.called_cells()]
        for q in cs:
            for s in q.shapes(k).each():
                if s.is_box(): b = s.box; s.box = b.moved(5, 0); n = f"宏里单元 {q.name} 的一个 Metal2 图形移了 {5 * L.dbu} um"; break
            else: continue
            break
    elif kind == "metal4":     # a piece of Metal4 over macro metal, away from the pins: 1 um around the middle of a macro Metal4 shape that is no pin
        pins = kdb.Region(); inpin = False; lay = None
        for l in open(f"/foss/pdks/ihp-sg13g2/libs.ref/sg13g2_sram/lef/{M}.lef"):
            w = l.split()
            if w[:1] == ["PIN"]: inpin = True
            elif w[:1] == ["OBS"]: inpin = False
            elif w[:1] == ["LAYER"]: lay = w[1]
            elif w[:1] == ["RECT"] and inpin and lay == "Metal4": pins.insert(D(*map(float, w[1:5])))
        m = kdb.Region(C.begin_shapes_rec(L.find_layer(50, 0))).merged(); free = (m - pins.sized(2000)).sized(-100).sized(100)
        if free.is_empty(): raise SystemExit("no macro Metal4 away from the pins")
        b = max(free.each(), key=lambda p: p.area()).bbox(); z = b.center(); q = kdb.Box(z.x - 500, z.y - 500, z.x + 500, z.y + 500).transformed(tr); T.shapes(L.find_layer(50, 0)).insert(q); n = f"宏上面画一块 1 um 见方的 Metal4：{q.to_dtype(L.dbu)}，不在引脚处"
    elif kind == "vddarray":   # every Via4 over the VDDARRAY! stripes of one macro deleted
        r = kdb.Region(); inpin = False; lay = None
        for l in open(f"/foss/pdks/ihp-sg13g2/libs.ref/sg13g2_sram/lef/{M}.lef"):
            w = l.split()
            if w[:1] == ["PIN"]: inpin = w[1] == "VDDARRAY!"
            elif w[:1] == ["OBS"]: inpin = False
            elif w[:1] == ["LAYER"]: lay = w[1]
            elif w[:1] == ["RECT"] and inpin and lay == "Metal4": r.insert(D(*map(float, w[1:5])))
        r = r.merged().transformed(tr); k = L.find_layer(66, 0); n0 = 0
        for it in list(T.each_inst()):       # power vias are cells of their own
            c = it.cell
            if c.name.startswith("RM_") or c.shapes(k).size() == 0 or it.is_regular_array(): continue
            if not (kdb.Region(it.bbox()) & r).is_empty(): n0 += c.shapes(k).size(); it.delete()
        s = T.shapes(k); z = [x for x in s.each_touching(r.bbox()) if not (kdb.Region(x.bbox()) & r).is_empty()]
        for x in z: s.erase(x); n0 += 1
        assert n0 > 100; n = f"宏 {tr} 的 VDDARRAY! 上的 {n0} 个 Via4 全删掉"
    L.write(dst); return n
def c_moved(c): g = c.w + "/b.gds"; c.note.append(gds("moved", G, g)); c.newgds(g); c.sh([sys.executable, K + "/macro_gds.py", g, c.rep + "/macro_gds.json"], "macro.txt")
def c_metal4(c): g = c.w + "/b.gds"; c.note.append(gds("metal4", G, g)); c.newgds(g); c.sh([sys.executable, K + "/macro_gds.py", g, c.rep + "/macro_gds.json"], "macro.txt")
def c_lvs_swap(c):
    """the extracted layout stays, two A_DOUT nets change places in the netlist it is compared with"""
    t = open(PNL()).read(); m = inst(t, MAC); b = m[0]; q = PIN(b, "A_DOUT"); x = [y.strip("\n") for y in q[1].strip().strip("{}").split(",")]; x[3], x[9] = x[9], x[3]
    f = c.w + "/b.pnl.v"; open(f, "w").write(t[:m.start()] + b.replace(q[0], ".A_DOUT({" + ",".join(x) + "})", 1) + t[m.end():]); c.note.append(f"网表里对调 {MAC} 的 A_DOUT 两位")
    c.sh(["bash", K + "/lvs.sh", G, f, c.w + "/lvs"], "lvs.txt"); j = json.load(open(c.w + "/lvs/lvs_result.json")); j["sha256"] = sha(G); c.put("lvs.json", j)
def c_lvs_vdda(c):
    g = c.w + "/b.gds"; c.note.append(gds("vddarray", G, g)); c.newgds(g); c.sh(["bash", K + "/lvs.sh", g, PNL(), c.w + "/lvs"], "lvs.txt"); j = json.load(open(c.w + "/lvs/lvs_result.json")); j["sha256"] = sha(g); c.put("lvs.json", j)
def c_pg_vdda(c):
    c.sh([sys.executable, K + "/macro_power.py", one(R + "/final/odb/*.odb"), c.rep + "/macro_power.json", "--break", MAC + "/VDDARRAY!"], "pg.txt"); c.note.append(f"版图数据库里删掉 {MAC}/VDDARRAY! 上的过孔")
def c_magic_in(c):
    """Magic on a small layout: the six macros where they are on the chip, nothing else, one of them with two Metal2 pieces 0.10 um apart"""
    import klayout.db as kdb
    L = kdb.Layout(); L.read(one(R + "/final/gds/*.gds")); T = L.cell("npu_top"); N = kdb.Layout(); N.dbu = L.dbu; P = N.create_cell("npu_top"); cell = None
    for n, i in enumerate([i for i in T.each_inst() if i.cell.name.startswith("RM_")]):
        if cell is None: cell = N.create_cell(i.cell.name); cell.copy_tree(i.cell); bad = N.create_cell(i.cell.name + "_BAD"); bad.copy_tree(i.cell)
        P.insert(kdb.CellInstArray((bad if n == 2 else cell).cell_index(), i.trans))
    k = N.find_layer(10, 0); free = kdb.Region(cell.bbox().enlarged(-20000)) - kdb.Region(cell.begin_shapes_rec(k)).merged().sized(600); f = max((free.sized(-700).sized(700)).each(), key=lambda p: p.area()).decompose_trapezoids(); b = max((kdb.Polygon(x) if not hasattr(x, "bbox") else x for x in f), key=lambda p: p.bbox().area()).bbox().center()
    for d in (-350, 50): bad.shapes(k).insert(kdb.Box(b.x + d, b.y - 300, b.x + d + 300, b.y + 300))
    g = c.w + "/b.gds"; N.write(g); c.note.append(f"一块宏里画两块相距 0.10 um 的 Metal2（宏坐标 {b.x * N.dbu:.2f}, {b.y * N.dbu:.2f}）")
    env = dict(os.environ, GDS=g, TOP="npu_top", OUT=c.w + "/drc.rpt")
    subprocess.call(["magic", "-dnull", "-noconsole", "-rcfile", "/foss/pdks/ihp-sg13g2/libs.tech/magic/ihp-sg13g2.magicrc", K + "/magic_macro.tcl"], env=env, stdin=subprocess.DEVNULL, stdout=open(c.w + "/magic.log", "w"), stderr=subprocess.STDOUT, cwd=c.w)
    c.sh([sys.executable, K + "/magic_split.py", c.w + "/drc.rpt", F + "/runs/macro/magic/drc.rpt", g, c.rep + "/magic_split.json"], "split.txt")


LIBI = "每个 corner 都读到了对应的 SRAM 库"; SL = "max slew（数据 1.0、时钟 0.60 ns，SRAM 脚再按库）"
CASES = {"lib_none": (c_lib_none, [LIBI]), "lib_typ": (c_lib_typ, [LIBI]), "unc_hold": (c_unc_hold, ["hold 实际扣的不确定度"]), "unc_setup": (c_unc_setup, ["setup 实际扣的不确定度"]),
         "sram_slew": (c_sram_slew, [SL]), "sram_cap": (c_sram_cap, ["max cap（单元库和 SRAM 库）"]), "clk_slew": (c_clk_slew, [SL]), "late": (c_late, ["skew 最差（触发器加 6 个 A_CLK）"]),
         "cut_clk": (c_cut_clk, ["没有时钟的触发器和 SRAM", "没有时钟到达时间的时钟脚"]), "bist": (c_bist, ["没有约束的端点", "没有时钟的触发器和 SRAM"]), "pulse": (c_pulse, ["时钟脉宽和最小周期"]),
         "less": (c_less, ["SRAM 宏的个数（网表和 GDS）", "时钟脚个数"]), "to_ff": (c_to_ff, ["SRAM 宏的个数（网表和 GDS）", "时钟脚个数"]),
         "moved": (c_moved, ["宏和 PDK 原件逐层相同"]), "metal4": (c_metal4, ["外面的金属碰到宏的内部"]), "magic_in": (c_magic_in, ["Magic DRC（宏外；宏内多出来的）"]),
         "lvs_swap": (c_lvs_swap, ["LVS"]), "lvs_vdda": (c_lvs_vdda, ["LVS"]), "pg_vdda": (c_pg_vdda, ["电源网断开（最终版图，含每块宏的 3 个电源脚）"])}
if __name__ == "__main__":
    if len(sys.argv) < 3: print(*CASES); sys.exit()
    sys.path.insert(0, A + "/scripts"); import judge_npu
    os.makedirs(KEEP, exist_ok=True); rc = 0; base = {i["item"] for i in judge_npu.judge(GOOD)[0] if not i["pass"]}
    for n in sys.argv[2:]:
        f, want = CASES[n]; c = Case(n); f(c); items, _ = judge_npu.judge(c.rep); bad = {i["item"]: [i["value"], i["detail"]] for i in items if not i["pass"]}
        ok = all(w in bad and w not in base for w in want); rc |= not ok
        json.dump({"case": n, "change": c.note, "expected": want, "caught": ok, "reported": {k: v for k, v in bad.items() if k not in base}, "already_failing": sorted(base)}, open(f"{KEEP}/{n}.json", "w"), indent=1, ensure_ascii=False)
        print(n, "抓到" if ok else "没抓到", c.note, {k: v for k, v in bad.items() if k not in base}, flush=True)
    sys.exit(rc)
