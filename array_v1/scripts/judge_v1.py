#!/usr/bin/env python3
"""Sign-off verdict for one run, spec v1.3 "签核定义". Every item is read from the
output of the tool that checked it; a missing file, a missing number or a check
that did not reach its end mark is a FAIL, never a zero.

usage: judge_v1.py REPORT_DIR [--json OUT] [--quiet]
REPORT_DIR (reports/<run>/, made by flow/signoff.sh) holds
  metrics.json          LibreLane final metrics        exit            LibreLane exit code
  resolved.json         LibreLane resolved config
  sta_signoff.json      scripts/sta_signoff.py (9 corners)
  fill_diff.json        checks/fill_diff.py            drc_{main,maximal,wide,antenna,density}.json
  rules.json            checks/rule_coverage.py        lvs.json, power_grid.json
  sta/<corner>/{setup,hold}_worst.rpt   the worst paths, for the uncertainty that was really applied
Exit code 0 only if every item passes. max fanout, IR drop and power are printed
as records and do not count.
"""
import json, os, re, sys

C9 = [f"{p}_{c}" for p in ("min", "nom", "max") for c in ("ss_1p08v_125c", "tt_1p20v_25c", "ff_1p32v_m40c")]
SKEW_LIMIT = 0.5   # ns, 5 % of the 10 ns period
UNCERTAINTY = {"setup": 0.25, "hold": 0.10}   # ns, spec v1.3, the same in all 9 corners
METRIC0 = [  # (class, item, LibreLane metric)
    ("版图", "布线 DRC", "route__drc_errors"),
    ("版图", "Magic DRC", "magic__drc_error__count"),
    ("版图", "非法重叠", "magic__illegal_overlap__count"),
    ("版图", "两份 GDS 的 XOR", "design__xor_difference__count"),
    ("版图", "天线（布线工具）", "route__antenna_violation__count"),
    ("连接", "电源网断开（LibreLane）", "design__power_grid_violation__count"),
    ("连接", "关键脚悬空", "design__critical_disconnected_pin__count"),
    ("综合", "没映射的单元", "design__instance_unmapped__count"),
    ("综合", "综合检查错误", "synthesis__check_error__count"),
]


def applied_uncertainty(d, kind, sta):
    """What the worst paths of the 9 corners really subtract. Returns (value, detail):
    the value furthest from the spec, or None if one corner cannot be read. The
    report has to be the one the verdict is about: same corner, same netlist name
    line, same slack as sta_signoff.json."""
    sign = -1 if kind == "setup" else 1; val = {}; err = []
    for c in C9:
        try: t = open(os.path.join(d, "sta", c, f"{kind}_worst.rpt")).read()
        except OSError: err.append(f"{c} 没有报告"); continue
        u = re.findall(r"^\s+(-?\d+\.\d+)\s+-?\d+\.\d+\s+clock uncertainty\s*$", t, re.M)
        k = re.findall(r"^\s+(-?\d+\.\d+)\s+slack \((?:MET|VIOLATED)\)", t, re.M); ws = sta.get(c, {}).get(f"{kind}_ws")
        if len(u) != 1 or len(k) != 1: err.append(f"{c} 读到 {len(u)} 个不确定度、{len(k)} 个余量"); continue
        if f"# corner {c}\n" not in t or ws is None or abs(float(k[0]) - ws) > 6e-5: err.append(f"{c} 的报告和 STA 汇总对不上"); continue
        val[c] = sign * float(u[0])
    if err: return None, "；".join(err[:3])
    w = max(C9, key=lambda c: abs(val[c] - UNCERTAINTY[kind])); return val[w], w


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
        v, w = applied_uncertainty(d, k, C)
        add("时序", f"{k} 实际扣的不确定度", v, v is not None and abs(v - UNCERTAINTY[k]) < 5e-5, f"= {UNCERTAINTY[k]:.2f} ns", w)
    v, w = corners("unconstrained", max); zero("时序", "没有约束的端点", v, w)
    v, w = corners("no_clock", max); zero("时序", "没有时钟的触发器", v, w)
    v, w = corners("no_input_delay", max); zero("时序", "没有输入延迟的输入口", v, w)
    m = rd("metrics.json") or {}
    un = [m.get(f"timing__unannotated_net_filtered__count__corner:{c}") for c in C9]
    v, w = corners("unannotated_real", max)
    zero("时序", "没有寄生参数的线", None if None in un or v is None else max(max(un), v), f"LibreLane 过滤后 {un and un[0]}，自己的 STA {v}")
    v, w = corners("skew", max); add("时钟", "skew 最差", v, v is not None and v <= SKEW_LIMIT, f"≤ {SKEW_LIMIT} ns", w)
    v, w = corners("ffs_no_arrival", max); zero("时钟", "没有时钟到达时间的触发器", v, w)
    for n, k in (("max slew（数据 1.0 / 时钟 0.60 ns）", "slew_vio"), ("max cap（单元库上限）", "cap_vio")):
        v, w = corners(k, max); zero("电气", n, v, w)
    for cl, n, k in METRIC0: zero(cl, n, m.get(k))

    a, b = m.get("design__lint_warning__count"), m.get("design__lint_error__count")
    zero("综合", "lint 警告和错误（含没有驱动的线）", None if a is None or b is None else a + b)
    a, b = m.get("design__inferred_latch__count"), (rd("sources.json") or {}).get("latch_cells")
    zero("综合", "latch", None if a is None or b is None else max(a, b), f"lint 推断 {a}，网表里的 latch 和时钟门控单元 {b}")
    j = rd("power_grid.json") or {}; zero("连接", "电源网断开（最终版图）", j.get("count") if j.get("complete") else None, str(j.get("nets", "")))
    fd = rd("fill_diff.json"); g = (fd or {}).get("filled_sha256")
    zero("版图", "填充前后除填充层外的差别", None if not fd or not fd.get("complete") else fd["differences"])
    for n, f in (("KLayout DRC 主规则（含推荐规则）", "drc_main"), ("KLayout DRC maximal（含推荐规则）", "drc_maximal"),
                 ("KLayout 宽线间距补查", "drc_wide"), ("密度", "drc_density"), ("天线（KLayout）", "drc_antenna")):
        j = rd(f + ".json") or {}
        val = j.get("count") if j.get("complete") else None; det = ", ".join(f"{k}: {x}" for k, x in j.get("rules", {}).items())
        if val is not None and (g is None or j.get("sha256") != g): val, det = None, "查的不是填充后的那份 GDS"
        zero("版图", n, val, det)
    r = rd("rules.json"); zero("版图", "没跑到的 KLayout 规则", None if not r else r.get("missing_count"), ", ".join((r or {}).get("missing", [])[:5]))
    j = rd("lvs.json") or {}; val = j.get("count") if j.get("complete") else None; det = str(j.get("final"))
    if val is not None and (g is None or j.get("sha256") != g): val, det = None, "查的不是填充后的那份 GDS"
    zero("连接", "LVS", val, det)
    if sta and m and sta.get("netlist_sha256") != (rd("sources.json") or {}).get("nl_sha256"):
        add("流程", "STA 用的网表就是最终网表", 1, False, "0")
    e = os.path.join(d, "exit"); x = open(e).read().strip() if os.path.exists(e) else ""
    zero("流程", "LibreLane 退出码", int(x) if x.lstrip("-").isdigit() else None)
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
