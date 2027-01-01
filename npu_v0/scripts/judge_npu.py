#!/usr/bin/env python3
"""Sign-off verdict for one run of npu_top, all 39 items of 整块签核定义v0.md v0.3
(from array_v1/scripts/judge_v1.py). Every item is read from the
output of the tool that checked it; a missing file, a missing number or a check
that did not reach its end mark is a FAIL, never a zero.

usage: judge_npu.py REPORT_DIR [--json OUT] [--quiet]
REPORT_DIR (reports/<run>/, made by flow/signoff.sh) holds
  metrics.json          LibreLane final metrics        exit            LibreLane exit code
  resolved.json         LibreLane resolved config
  sta_signoff.json      scripts/sta_signoff.py (9 corners)
  fill_diff.json        checks/fill_diff.py            drc_{main,maximal,wide,antenna,density}.json
  rules.json            checks/rule_coverage.py        lvs.json, power_grid.json, macro_power.json
  macro_gds.json        checks/macro_gds.py            magic_split.json  checks/magic_split.py
  sta/<corner>/{setup,hold}_{ff,sram}.rpt   the worst paths into both kinds of endpoint, for the uncertainty that was really applied
Exit code 0 only if every item passes. max fanout, IR drop and power are printed
as records and do not count.
"""
import json, os, re, sys

C9 = [f"{p}_{c}" for p in ("min", "nom", "max") for c in ("ss_1p08v_125c", "tt_1p20v_25c", "ff_1p32v_m40c")]
SKEW_LIMIT = 0.5   # ns, 5 % of the 10 ns period
UNCERTAINTY = {"setup": {"ff": 0.25, "sram": 0.25}, "hold": {"ff": 0.10, "sram": 0.15}}   # ns, the same in all 9 corners
SRAMS, FFS, TIED = 6, 14598, 6 * 208
METRIC0 = [  # (class, item, LibreLane metric)
    ("版图", "布线 DRC", "route__drc_errors"),
    ("版图", "非法重叠", "magic__illegal_overlap__count"),
    ("版图", "两份 GDS 的 XOR", "design__xor_difference__count"),
    ("版图", "天线（布线工具）", "route__antenna_violation__count"),
    ("连接", "电源网断开（LibreLane）", "design__power_grid_violation__count"),
    ("连接", "关键脚悬空", "design__critical_disconnected_pin__count"),
    ("综合", "没映射的单元", "design__instance_unmapped__count"),
    ("综合", "综合检查错误", "synthesis__check_error__count"),
]


def applied_uncertainty(d, kind, sta):
    """What the worst paths of the 9 corners really subtract, into flip-flops and into SRAMs. Returns (ok, value, detail);
    value None if one report cannot be read. Each report has to be the one the verdict is about: same corner, the right kind
    of endpoint, and the smaller one of the two slacks is the worst slack of sta_signoff.json."""
    sign = -1 if kind == "setup" else 1; val = {}; err = []
    for c in C9:
        sl = []
        for t in ("ff", "sram"):
            try: x = open(os.path.join(d, "sta", c, f"{kind}_{t}.rpt")).read()
            except OSError: err.append(f"{c} {t} 没有报告"); continue
            u = re.findall(r"^\s+(-?\d+\.\d+)\s+-?\d+\.\d+\s+clock uncertainty\s*$", x, re.M)
            k = re.findall(r"^\s+(-?\d+\.\d+)\s+slack \((?:MET|VIOLATED)\)", x, re.M); e = re.search(r"^Endpoint: (\S+)", x, re.M)
            if len(u) != 1 or len(k) != 1 or not e: err.append(f"{c} {t} 读到 {len(u)} 个不确定度、{len(k)} 个余量"); continue
            if f"# corner {c}\n" not in x or e[1].endswith("u_macro") != (t == "sram"): err.append(f"{c} {t} 的报告不是这个 corner 或这类终点"); continue
            val[c, t] = sign * float(u[0]); sl.append(float(k[0]))
        ws = sta.get(c, {}).get(f"{kind}_ws")
        # paths to output ports are in the overall worst slack too: it can be smaller than both, never larger
        if len(sl) == 2 and (ws is None or ws > min(sl) + 6e-5): err.append(f"{c} 的报告和 STA 汇总对不上")
    if err: return False, None, "；".join(err[:3])
    off = {k: v for k, v in val.items() if abs(v - UNCERTAINTY[kind][k[1]]) > 5e-5}
    if off: k, v = next(iter(off.items())); return False, v, f"{k[0]} 到{'触发器' if k[1] == 'ff' else ' SRAM'} 扣的是 {v}，{len(off)} 处不对"
    return True, UNCERTAINTY[kind]["ff"], f"9 个 corner 到触发器 {UNCERTAINTY[kind]['ff']:.2f}、到 SRAM {UNCERTAINTY[kind]['sram']:.2f}"


def judge(d):
    def rd(f):
        try: return json.load(open(os.path.join(d, f)))
        except Exception: return None
    items = []   # class, item, value, limit, verdict, detail

    def add(cl, name, val, ok, limit="0", detail=""):
        items.append({"class": cl, "item": name, "value": val, "limit": limit,
                      "pass": bool(ok) and val is not None, "detail": detail if val is not None else (detail or "数据缺失")})

    def zero(cl, name, val, detail=""):
        add(cl, name, val, isinstance(val, (int, float)) and val == 0, "0", detail)

    sta = rd("sta_signoff.json"); C = (sta or {}).get("corners", {})
    bad = [c for c in C9 if not C.get(c, {}).get("complete")]

    def corners(key, f):
        """worst value over the 9 corners; None if any corner lacks it"""
        v = {c: C.get(c, {}).get(key) for c in C9}
        if bad or any(x is None for x in v.values()): return None, "缺 corner: " + ",".join(bad or [c for c in C9 if v[c] is None])
        w = f(v, key=v.get); return v[w], w
    for n, k in (("setup 最差", "setup_ws"), ("hold 最差", "hold_ws")):
        v, w = corners(k, min); add("时序", n, v, v is not None and v >= 0, "≥ 0 ns", w)
    for k in ("setup", "hold"):
        ok, v, w = applied_uncertainty(d, k, C)
        add("时序", f"{k} 实际扣的不确定度", v, ok, f"触发器 {UNCERTAINTY[k]['ff']:.2f}、SRAM {UNCERTAINTY[k]['sram']:.2f} ns", w)
    N = (sta or {}).get("in_netlist") or {}; wrong = N.get("tied_wrong"); tied_ok = wrong == [] and N.get("tied_ok") == TIED
    tie = f"接死的脚 {N.get('tied_ok')} 个接对" + (f"，{len(wrong)} 个不对：{wrong[0]}" if wrong else "")
    for n, k in (("没有约束的端点", "unconstrained"), ("没有时钟的触发器和 SRAM", "no_clock")):
        v, w = corners(k, max); v = None if v is None or wrong is None else v + len(wrong) + (0 if tied_ok else 1); zero("时序", n, v, f"{w}；{tie}")
    v, w = corners("no_input_delay", max); zero("时序", "没有输入延迟的输入口", v, w)
    ok = [C.get(c, {}).get("sram_lib_ok") for c in C9]; v = None if bad or None in ok else min(ok)
    add("时序", "每个 corner 都读到了对应的 SRAM 库", v, v == SRAMS and all(C[c].get("srams") == SRAMS for c in C9), f"{SRAMS} 块", "" if v is None else C9[ok.index(v)])
    a, w = corners("pulse_vio", max); b, w2 = corners("period_vio", max)
    zero("时序", "时钟脉宽和最小周期", None if a is None or b is None else a + b, f"脉宽 {a}，最小周期 {b}（{w}）")
    m = rd("metrics.json") or {}
    un = [m.get(f"timing__unannotated_net_filtered__count__corner:{c}") for c in C9]
    v, w = corners("unannotated_real", max)
    zero("时序", "没有寄生参数的线", None if None in un or v is None else max(max(un), v), f"LibreLane 过滤后 {un and un[0]}，自己的 STA {v}")
    v, w = corners("skew", max); add("时钟", "skew 最差（触发器加 6 个 A_CLK）", v, v is not None and v <= SKEW_LIMIT, f"≤ {SKEW_LIMIT} ns", w)
    v, w = corners("no_arrival", max); zero("时钟", "没有时钟到达时间的时钟脚", v, w)
    p = {c: C.get(c, {}).get("clock_pins") for c in C9}; v = None if bad or None in p.values() else next((x for x in p.values() if x != FFS + SRAMS), FFS + SRAMS)
    add("时钟", "时钟脚个数", v, v == FFS + SRAMS and N.get("dff") == FFS, f"= {FFS + SRAMS}", f"最终网表里触发器 {N.get('dff')}、SRAM {N.get('srams')}")
    a, w = corners("slew_vio", max); b, w2 = corners("clock_slew_vio", max); miss, _ = corners("clock_net_pins_without_slew", max)
    wc = max((C[c]["clock_slew_worst"] + [c] for c in C9 if C.get(c, {}).get("clock_slew_worst")), default=None)
    zero("电气", "max slew（数据 1.0、时钟 0.60 ns，SRAM 脚再按库）", None if a is None or b is None or miss != 0 else a + b, f"工具报 {a}（{w}），时钟脚逐个查 {b}，时钟最大 {wc and f'{wc[0]} ns {wc[1]} {wc[2]}'}")
    v, w = corners("cap_vio", max); zero("电气", "max cap（单元库和 SRAM 库）", v, w)
    for cl, n, k in METRIC0: zero(cl, n, m.get(k))

    j = rd("magic_split.json") or {}; zero("版图", "Magic DRC（宏外；宏内多出来的）", j.get("count") if j.get("complete") else None, f"宏外 {j.get('outside')}，宏内 {j.get('inside')} 条，其中单独查宏也有 {j.get('inside_known')}，多出来 {j.get('inside_extra')}")
    a, b = m.get("design__lint_warning__count"), m.get("design__lint_error__count")
    zero("综合", "lint 警告和错误（含没有驱动的线）", None if a is None or b is None else a + b)
    a, b = m.get("design__inferred_latch__count"), (rd("sources.json") or {}).get("latch_cells")
    zero("综合", "latch", None if a is None or b is None else max(a, b), f"lint 推断 {a}，网表里的 latch 和时钟门控单元 {b}")
    j = rd("power_grid.json") or {}; q = rd("macro_power.json") or {}; ok = j.get("complete") and q.get("complete") and q.get("macros") == SRAMS
    zero("连接", "电源网断开（最终版图，含每块宏的 3 个电源脚）", j["count"] + q["count"] if ok else None, f"{j.get('nets', '')}，宏的电源脚 {3 * SRAMS} 个，没接上 {q.get('count')} {q.get('bad', '')}")
    fd = rd("fill_diff.json"); g = (fd or {}).get("filled_sha256")
    zero("版图", "填充前后除填充层外的差别", None if not fd or not fd.get("complete") else fd["differences"])
    for n, f in (("KLayout DRC 主规则（含推荐规则）", "drc_main"), ("KLayout DRC maximal（含推荐规则）", "drc_maximal"),
                 ("KLayout 宽线间距补查", "drc_wide"), ("密度", "drc_density"), ("天线（KLayout）", "drc_antenna")):
        j = rd(f + ".json") or {}
        val = j.get("count") if j.get("complete") else None; det = ", ".join(f"{k}: {x}" for k, x in j.get("rules", {}).items())
        if val is not None and (g is None or j.get("sha256") != g): val, det = None, "查的不是填充后的那份 GDS"
        zero("版图", n, val, det)
    r = rd("rules.json"); zero("版图", "没跑到的 KLayout 规则", None if not r else r.get("missing_count"), ", ".join((r or {}).get("missing", [])[:5]))
    j = rd("macro_gds.json") or {}; ok = j.get("complete") and g is not None and j.get("sha256") == g; det = "" if ok or not j else "查的不是填充后的那份 GDS"
    zero("版图", "宏和 PDK 原件逐层相同", j["differences_from_pdk"] if ok else None, det or f"{j.get('macros')} 块，{j.get('layers_compared')} 层，{j.get('different_layers')}")
    zero("版图", "外面的金属碰到宏的内部", j["touch_count"] if ok else None, det or str(j.get("touch", "")))
    a, b = N.get("srams"), j.get("macros") if ok else None
    add("综合", "SRAM 宏的个数（网表和 GDS）", None if a is None or b is None else (b if a == SRAMS else a), a == b == SRAMS == j.get("macros_directly_in_top"), f"= {SRAMS}", f"网表 {a}，GDS {b}")
    j = rd("lvs.json") or {}; val = j.get("count") if j.get("complete") else None; det = str(j.get("final"))
    if val is not None and (g is None or j.get("sha256") != g): val, det = None, "查的不是填充后的那份 GDS"
    zero("连接", "LVS", val, det)
    if sta and m and sta.get("netlist_sha256") != (rd("sources.json") or {}).get("nl_sha256"):
        add("流程", "STA 用的网表就是最终网表", 1, False, "0")
    e = os.path.join(d, "exit"); x = open(e).read().strip() if os.path.exists(e) else ""
    zero("流程", "LibreLane 退出码", int(x) if x.lstrip("-").isdigit() else None)
    assert len(items) == 39 or sta and m and sta.get("netlist_sha256") != (rd("sources.json") or {}).get("nl_sha256"), len(items)
    rec = {"max fanout 违例（最多的 corner）": m.get("design__max_fanout_violation__count"),
           "IR drop 最差 (V)": m.get("ir__drop__worst"), "功耗 (W)": m.get("power__total")}
    return items, rec


def main():
    d = sys.argv[1]; items, rec = judge(d); clean = all(i["pass"] for i in items)
    out = {"report": os.path.basename(os.path.abspath(d)), "signoff_clean": clean,
           "fail_reasons": [i["item"] for i in items if not i["pass"]], "items": items, "records": rec}
    if "--json" in sys.argv: json.dump(out, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=1, ensure_ascii=False)
    if "--quiet" not in sys.argv:
        for i in items:
            v = i["value"]; v = f"{v:.4f}" if isinstance(v, float) else v
            print(f"{'过' if i['pass'] else '没过'}\t{i['class']}\t{i['item']}\t{v}\t{i['limit']}\t{i['detail']}")
        for k, v in rec.items(): print(f"记录\t{k}\t{v}")
    print("SIGNOFF", "CLEAN" if clean else "NOT CLEAN: " + ", ".join(out["fail_reasons"]))
    sys.exit(0 if clean else 1)


if __name__ == "__main__":
    main()
