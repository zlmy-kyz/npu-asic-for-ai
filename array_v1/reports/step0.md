# 阵列 v1 第 0 步报告（N = 2，IHP SG13G2，EZ130）

基于提交 `a33ade5`（规格 v1.1）。RTL 和 `7a300d0` 相同，没有改过。跑的时间：2026-12-29。

## 结论

- **N = 2 全流程跑到 GDS，用建议的提取规则，9 个 corner、签核每一项都是 0 违例。** 最差 setup +2.961 ns（max × 慢），最差 hold +0.017 ns（min × 快）。
- 每一项检查都有反例，37 个全部抓到。反例还查出工具自己有几处漏报，已经补上（见“反例”）。
- 形式等价：综合网表、最终网表都证明和 RTL 等价。门级仿真 A3、A4、A7、A10（100 块）全过。
- **PDK 的 magic 提取规则（min / nom / max）把线间电容算大了约 4 倍。** 签核用哪套规则要你定，见下一节。
- 没有剩下的违例，也没有哪一项在 IHP 上查不了。N = 8 没有开始。

## 要你定的

**提取规则用哪一套？** 建议选 1。上面的“每一项都是 0”是按选 1 算的。

| 选项 | 做法 | N = 2 的结果 | 代价 |
| --- | --- | --- | --- |
| **1（建议）** | nom 用 PDK 默认的 `IHP_rcx_patterns.rules`；min、max 用它乘 0.87 和 1.11 | 全部是 0 违例 | min、max 是推出来的，不是 PDK 给的现成文件 |
| 2 | 9 个 corner 都用 magic 那三份 | 按规格表的线参数布线：setup −0.546 ns，max slew 161 条。换成按 magic 拟合的线参数重跑（`n2m`）：setup +2.130，hold −0.007 | setup 被多扣约 0.8 ns，N = 8 更难过；hold 反而偏乐观，见下 |
| 3 | nom 用 patterns，min、max 用 magic | 没有单独跑，等于选项 2 的 min、max | 同一根线 nom 比 min 还小，三个 corner 对不上 |

选 1 的理由在“提取规则”一节。选 2 有一个容易忽略的风险：电容算大了，线变慢，hold 看起来更宽裕。同一个版图，快条件的 hold 用 patterns 是 +0.028，用 magic nom 是 +0.046。

## 环境

| 项 | 值 |
| --- | --- |
| 镜像 | `hpretl/iic-osic-tools` 2026.12，`sha256:2a21dd4f866df8b10a2ec1754348306339087e0315be6b7915a699a2aa869c19` |
| PDK `COMMIT` | `141fa84d3efdc1e6e65236e1896f7f1b0ed2bc02` |
| 流程 | LibreLane 3.1.0.dev8；OpenROAD 26Q4；OpenSTA 3.1.0；Yosys 0.71（b4c586fd3） |
| 版图检查 | KLayout 0.30.14；Magic 8.3.715；netgen 1.5.336 |
| 仿真 | Icarus 14.0 devel（s20260301-1515-g8e688c34）；cocotb 2.1.0；Verilator 5.054 |

PDK 的 `versions.txt` 里写的是 KLayout 0.30.5、Magic 8.3.589，镜像里的更新，没有另外换版本。

## 检查能不能做

全部能做。数字来自 `reports/n2/verdict.json`，由 `scripts/judge_v1.py` 判；缺数据算没过。

| 类 | 项 | 工具 | N = 2 结果 | 上限 | 过没过 |
| --- | --- | --- | --- | --- | --- |
| 时序 | setup 最差 | OpenSTA（`scripts/sta_signoff.py`） | 2.961 | ≥ 0 ns | 过 |
| 时序 | hold 最差 | OpenSTA（`scripts/sta_signoff.py`） | 0.017 | ≥ 0 ns | 过 |
| 时序 | 没有约束的端点 | OpenSTA（`scripts/sta_signoff.py`） | 0 | 0 | 过 |
| 时序 | 没有时钟的触发器 | OpenSTA（`scripts/sta_signoff.py`） | 0 | 0 | 过 |
| 时序 | 没有输入延迟的输入口 | OpenSTA（`scripts/sta_signoff.py`） | 0 | 0 | 过 |
| 时序 | 没有寄生参数的线 | OpenSTA（`scripts/sta_signoff.py`） | 0 | 0 | 过 |
| 时钟 | skew 最差 | OpenSTA（`scripts/sta_signoff.py`） | 0.033 | ≤ 0.5 ns | 过 |
| 时钟 | 没有时钟到达时间的触发器 | OpenSTA（`scripts/sta_signoff.py`） | 0 | 0 | 过 |
| 电气 | max slew（数据 1.0 / 时钟 0.60 ns） | OpenSTA（`scripts/sta_signoff.py`） | 0 | 0 | 过 |
| 电气 | max cap（单元库上限） | OpenSTA（`scripts/sta_signoff.py`） | 0 | 0 | 过 |
| 版图 | 布线 DRC | OpenROAD 详细布线 | 0 | 0 | 过 |
| 版图 | Magic DRC | Magic，填充前的版图 | 0 | 0 | 过 |
| 版图 | 非法重叠 | Magic 提取 | 0 | 0 | 过 |
| 版图 | 两份 GDS 的 XOR | KLayout | 0 | 0 | 过 |
| 版图 | 天线（布线工具） | OpenROAD | 0 | 0 | 过 |
| 连接 | 电源网断开（LibreLane） | OpenROAD，布局前 | 0 | 0 | 过 |
| 连接 | 关键脚悬空 | LibreLane odbpy | 0 | 0 | 过 |
| 综合 | 没映射的单元 | Yosys | 0 | 0 | 过 |
| 综合 | 综合检查错误 | Yosys | 0 | 0 | 过 |
| 综合 | lint 警告和错误（含没有驱动的线） | Verilator | 0 | 0 | 过 |
| 综合 | latch | Verilator + 数网表 | 0 | 0 | 过 |
| 连接 | 电源网断开（最终版图） | OpenROAD（`checks/power_grid.sh`） | 0 | 0 | 过 |
| 版图 | 填充前后除填充层外的差别 | KLayout（`checks/fill_diff.py`） | 0 | 0 | 过 |
| 版图 | KLayout DRC 主规则（含推荐规则） | KLayout（`checks/klayout_deck.py`），填充后 | 0 | 0 | 过 |
| 版图 | KLayout DRC maximal（含推荐规则） | KLayout（`checks/klayout_deck.py`），填充后 | 0 | 0 | 过 |
| 版图 | KLayout 宽线间距补查 | KLayout（`checks/klayout_deck.py`），填充后 | 0 | 0 | 过 |
| 版图 | 密度 | KLayout（`checks/klayout_deck.py`），填充后 | 0 | 0 | 过 |
| 版图 | 天线（KLayout） | KLayout（`checks/klayout_deck.py`），填充后 | 0 | 0 | 过 |
| 版图 | 没跑到的 KLayout 规则 | `checks/rule_coverage.py` | 0 | 0 | 过 |
| 连接 | LVS | Magic 提取 + netgen（`checks/lvs.sh`），填充后 | 0 | 0 | 过 |
| 流程 | LibreLane 退出码 | LibreLane | 0 | 0 | 过 |

| corner | setup 最差（ns） | hold 最差（ns） | 原始 skew（ns） | max slew | max cap |
| --- | --- | --- | --- | --- | --- |
| min_ss_1p08v_125c | +3.390 | +0.398 | 0.027 | 0 | 0 |
| min_tt_1p20v_25c | +5.818 | +0.156 | 0.021 | 0 | 0 |
| min_ff_1p32v_m40c | +6.675 | +0.017 | 0.018 | 0 | 0 |
| nom_ss_1p08v_125c | +3.161 | +0.424 | 0.031 | 0 | 0 |
| nom_tt_1p20v_25c | +5.675 | +0.172 | 0.023 | 0 | 0 |
| nom_ff_1p32v_m40c | +6.620 | +0.028 | 0.019 | 0 | 0 |
| max_ss_1p08v_125c | +2.961 | +0.445 | 0.033 | 0 | 0 |
| max_tt_1p20v_25c | +5.553 | +0.186 | 0.025 | 0 | 0 |
| max_ff_1p32v_m40c | +6.574 | +0.037 | 0.020 | 0 | 0 |

- skew 是触发器时钟脚最早和最晚的到达时间差，不含不确定度和降额。每个触发器的到达时间在 `reports/n2/sta/<corner>/clock_arrival.rpt`。
- 没有寄生参数的只有 11 个 `clkload*/Y`，是时钟树的平衡负载，输出不接任何东西。
- 只记录不判：IR drop 最差 0.82 mV，功耗 3.73 mW（LibreLane 默认翻转率），max fanout 违例 0。

**和规格想的不一样的地方**

- LVS 不用 LibreLane 自带的那一步。它读不懂 EZ130 的 CDL，把单元都当成没有器件，跑了一分多钟没有结果。改成从填充后的 GDS 提取到晶体管再比。
- Magic DRC 查的是填充前的版图。填充后的跑了将近 9 分钟没有结束，停掉了。填充本身由 KLayout 的全部规则查。填充前，N = 2 用了 3 分钟，N = 8 按 16 倍的规模推算约 50 分钟。
- PDK 的填充脚本要有密封环才填，而且金属达不到 35%。金属和 Activ 用了你 SoC 的填充脚本。
- 填充金属的寄生没有进时序。LVS 用的是填充后的版图，另外证明了填充只加了填充层的图形。
- `ANTENNA2` 不在 liberty 里，天线二极管的输入电容不进时序。这次没有插二极管，N = 8 如果插了要留意。
- `clk` 输入翻转时间 0.15 ns 只在理想时钟时起作用（和 v0 一样）；时钟树做完后，端口上的翻转时间由 `BUFX4` 驱动算出来，和线长有关。

## 反例

除了“数据缺失”那几个，都是改版图、网表、约束、寄生或 RTL，再用同一个工具重跑；判决由签核脚本给。日志在 `reports/neg/<名字>/`。

| 反例 | 弄坏了什么 | 判决里该报的项：正常 → 弄坏后 | 报没报 |
| --- | --- | --- | --- |
| [`antenna`](neg/antenna/) | 60 x 60 um Metal3 plate outside the die on input clk, joined at (0.2, 111.300); net has no diode | 天线（KLayout）：0 → 20 | 报了 |
| [`antenna_router`](neg/antenna_router/) | 输入线 in_a[0] 多绕约 800 um 的 Metal3，没有二极管 | 天线（布线工具）：0 → 1 | 报了 |
| [`density`](neg/density/) | all Metal3 fill removed (3856 shapes in the cells) | 密度：0 → 1 | 报了 |
| [`fill_changed`](neg/fill_changed/) | Metal4 square 0.20 x 0.20 um at (100, 100) | 填充前后除填充层外的差别：0 → 1 | 报了 |
| [`hold`](neg/hold/) | SDC：时钟不确定度 0.25 → 0.90 ns（1 处） | hold 最差：0.017 → -0.633 | 报了 |
| [`latch`](neg/latch/) | drain_ctrl.sv 里加一个 latch；LibreLane 退出码 2；没有产出网表 | latch：0 → 无数据；LibreLane 退出码：0 → 2 | 报了 |
| [`latch_lint`](neg/latch_lint/) | drain_ctrl.sv 里用 always @* 漏写 else，推断出 latch（开 lint）；LibreLane 退出码 2；没有产出网表 | latch：0 → 无数据 | 报了 |
| [`latch_mapped`](neg/latch_mapped/) | 同上，但给 latch 配了映射，综合能做完；LibreLane 退出码 0；网表里的 latch 单元 1 个 | latch：0 → 1 | 报了 |
| [`loop`](neg/loop/) | drain_ctrl.sv 里接出一个组合逻辑环；LibreLane 退出码 2；网表里的 latch 单元 0 个 | 综合检查错误：0 → 1；LibreLane 退出码：0 → 2 | 报了 |
| [`maximal`](neg/maximal/) | Metal2 fill 0.70 x 5 um at (293.000, 0) | KLayout DRC maximal（含推荐规则）：0 → 1 | 报了 |
| [`miss_corner`](neg/miss_corner/) | max 寄生的 SPEF 不给，9 个 corner 只剩 6 个 | setup 最差：2.961 → 无数据；hold 最差：0.017 → 无数据；skew 最差：0.033 → 无数据 | 报了 |
| [`miss_exit`](neg/miss_exit/) | 删掉退出码文件 | LibreLane 退出码：0 → 无数据 | 报了 |
| [`miss_kill`](neg/miss_kill/) | KLayout 主规则跑到一半被杀掉（timeout） | KLayout DRC 主规则（含推荐规则）：0 → 无数据 | 报了 |
| [`miss_metric`](neg/miss_metric/) | 指标文件里没有 design__xor_difference__count（XOR 没跑） | 两份 GDS 的 XOR：0 → 无数据 | 报了 |
| [`no_input_delay`](neg/no_input_delay/) | SDC：删掉一个输入口的 set_input_delay（1 处） | 没有输入延迟的输入口：0 → 1 | 报了 |
| [`open`](neg/open/) | Via2 of net g_row\[1\].g_col\[1\].u_pe._0109_ at (208.950, 135.660) removed | LVS：0 → 2 | 报了 |
| [`overlap`](neg/overlap/) | 单元 _072_（NAND2X4）右移 0.24 um，压在右边的单元上 | 非法重叠：0 → 4 | 报了 |
| [`pdn`](neg/pdn/) | 电源网里去掉标准单元电源轨和竖条之间的过孔 | 电源网断开（LibreLane）：0 → 2222 | 报了 |
| [`pdn_final`](neg/pdn_final/) | 最终版图里删掉一条 VPWR 电源轨上的全部过孔 | 电源网断开（最终版图）：0 → 880 | 报了 |
| [`pin`](neg/pin/) | 断开 _072_（NAND2X4）的输入脚 A，原来接 net249 | 关键脚悬空：0 → 1 | 报了 |
| [`rail_open`](neg/rail_open/) | 4 Via1 arrays on the VPWR rail at y = 137.760 removed | LVS：0 → 2 | 报了 |
| [`recommended`](neg/recommended/) | TopMetal2 plates 6 and 2.5 um wide, 60 um long, 3 um apart, at (303.000, 0.000), outside the array | KLayout DRC 主规则（含推荐规则）：0 → 1 | 报了 |
| [`route_drc`](neg/route_drc/) | 详细布线只做 1 轮优化就停 | 布线 DRC：0 → 677 | 报了 |
| [`rule_missing`](neg/rule_missing/) | 故意不跑 maximal 规则 | 没跑到的 KLayout 规则：0 → 270 | 报了 |
| [`setup`](neg/setup/) | SDC：时钟周期 10 → 3 ns（1 处） | setup 最差：2.961 → -4.039 | 报了 |
| [`short`](neg/short/) | Metal2 bar x 6.510-6.930 y 111.930 joins nets net226 and clknet_leaf_2_clk | LVS：0 → 2 | 报了 |
| [`skew`](neg/skew/) | SPEF：时钟末级线 clknet_leaf_0_clk 多加 3 pF | skew 最差：0.033 → 1.912 | 报了 |
| [`slew_cap`](neg/slew_cap/) | SPEF：信号线 _000_ 多加 1 pF | max slew（数据 1.0 / 时钟 0.60 ns）：0 → 2；max cap（单元库上限）：0 → 1 | 报了 |
| [`spacing`](neg/spacing/) | Metal2 bar 0.10 um from net net226 at (6.110, 111.930) | KLayout DRC 主规则（含推荐规则）：0 → 3 | 报了 |
| [`spacing_magic`](neg/spacing_magic/) | Metal2 bar 0.10 um from net net226 at (6.110, 111.930) | Magic DRC：0 → 4 | 报了 |
| [`stale_gds`](neg/stale_gds/) | Metal4 square 0.20 x 0.20 um at (100, 100)；DRC、LVS 的结果仍是改动前那份 GDS 的（sha256 对不上） | LVS：0 → 无数据；密度：0 → 无数据；天线（KLayout）：0 → 无数据 | 报了 |
| [`unannotated`](neg/unannotated/) | SPEF：删掉内部信号线 _000_ 的整段寄生 | 没有寄生参数的线：0 → 1 | 报了 |
| [`unconstrained`](neg/unconstrained/) | SDC：删掉一个输出口的 set_output_delay（1 处） | 没有约束的端点：0 → 1 | 报了 |
| [`undriven`](neg/undriven/) | drain_ctrl.sv 里用一根没有驱动的线（开 lint）；LibreLane 退出码 0；网表里的 latch 单元 0 个 | lint 警告和错误（含没有驱动的线）：0 → 1 | 报了 |
| [`unmapped`](neg/unmapped/) | drain_ctrl.sv 里加一个三态门，映射文件里没有它，留下没映射的 $_TBUF_；LibreLane 退出码 2；网表里的 latch 单元 0 个 | 没映射的单元：0 → 无数据；LibreLane 退出码：0 → 2 | 报了 |
| [`wide_both`](neg/wide_both/) | two Metal2 plates 1 x 20 um, 0.21 um apart, at (283.000, 0.000), outside the array | KLayout 宽线间距补查：0 → 2 | 报了 |
| [`xor`](neg/xor/) | KLayout 的 GDS：Metal4 square 0.20 x 0.20 um at (100, 100) | 两份 GDS 的 XOR：0 → 1 | 报了 |

形式等价和门级仿真的反例：

| 反例 | 结果 | 日志 |
| --- | --- | --- |
| 最终网表里一个 `XNOR2X1` 换成 `XOR2X1`，做等价 | 495 点里 1 点证不出来，报了 | `reports/formal/cut_n2_neg_gate.log` |
| 最终网表里一个触发器的时钟加反相器 | 时钟检查报 `clock is inverted` | `reports/formal/cut_n2_neg_clock.pair.txt` |
| 同样换一个门，跑 A3、A4、A7 | 3 项全部失败 | `reports/gls/n2_neg_gate.log` |

**反例查出来的漏报**（原因和补法见 `ISSUES_array_v1.md` 第 9 条）：

- PDK 的宽线间距规则（`M1.e`、`M1.f`、`Mn.e`、`Mn.f`、`TM2.bR`），两条线都宽时不报。补了一遍，N = 2 是 0 条。你的 SoC 用的是同一套规则，值得补查一次。
- LibreLane 数“没有寄生参数的线”时，内部线会漏。
- LibreLane 数 latch 时，`always_latch` 写的不算。
- 没有驱动的线会被 LibreLane 悄悄接到 0。

## KLayout 规则对照

参照是 PDK 自己的 `run_drc.py`，对同一份填充后的 GDS、打开天线和密度跑一遍，它跑了 39 组规则（`rule_decks/` 下的 41 个文件都用到了），共 868 个规则名。我们跑到的也是这 868 个，**缺 0 个**。完整名单在 `reports/n2/klayout_rules.md`。

| 规则组 | 规则名数量 | LibreLane 流程原来跑到的 | 怎么补的 | N = 2 |
| --- | --- | --- | --- | --- |
| 主规则 `ihp-sg13g2.drc` | 560 | 549，而且是填充前的版图；推荐规则默认关着，少 11 个 | 打开推荐规则，对填充后的版图重跑 | 0 |
| `sg13g2_maximal.drc` | 272（2 个和主规则重名） | 0 | 单独跑 | 0 |
| 天线 `antenna.drc` | 31 | 0 | 单独跑，加了结束标记 | 0 |
| 密度 `density.drc` | 7 | 0 | 单独跑 | 0 |
| 宽线间距补查 `wide_space.drc` | 11（和上面重名） | — | PDK 规则会漏，自己加的 | 0 |

- 主规则里原来没跑到的 11 个推荐规则：`TM2.bR`、`Pad.fR_M1`～`M5`、`Pad.fR_TM1`、`Pad.fR_TM2`、`npn13G2.bR`、`npn13G2L.cR`、`npn13G2V.cR`。
- 密度的其他规则（`M1.j`、`AFil.g`、`GFil.g` 等）只在违反时才写进报告，所以不在 868 里；`MIM.gR` 和 `Seal.l` 也一样，要 MIM 面积超标、或者版图有密封环才写。密度规则确实跑了，各层的密度数值在日志里：Activ 35.7%，Metal1 36.0%，Metal2 36.8%，Metal3 39.2%，Metal4 42.0%，Metal5 42.0%，都在 35%～60% 之内。Activ 和 Metal1 离下限很近，因为 N = 2 的边框占比大。
- maximal 有用：填充脚本的中间一版，天线和密度都是 0，maximal 报了 326 条。

## 剩下的违例

没有。做的过程中碰到、已经修好的：

| 项 | 条数和位置 | 原因 | 改了什么 | N = 8 会不会出现 |
| --- | --- | --- | --- | --- |
| 时钟树后修保持时间修不完 | 1984 个缓冲器还没修完，流程停下 | 余量 0.15 ns 太大 | 余量改 0.05 ns（改 1 次） | 用新配置不会停，但缓冲器会很多 |
| Metal1 间距 | 1 条，(131.8, 25.3)，0.17，要 0.18 | 缓冲器和它的负载紧贴，是同一根线 | 缓冲器两边各空 1 格（改 1 次） | 不改会多次出现，已经改了 |
| Activ 填充间距等 | maximal 326 条，主规则 68 条 | 两套 Activ 填充叠在一起 | 只留一套（改 1 次） | 不会 |

## 提取规则

同一个布完线的版图（`n2`），每套规则各提取一次。时序是同一个 nom corner 换不同的规则。

| 规则 | 总电容（pF） | 是 patterns 的几倍 | 其中线间耦合（pF） | setup 最差，慢（ns） | hold 最差，快（ns） |
| --- | --- | --- | --- | --- | --- |
| `IHP_rcx_patterns.rules` | 13.89 | 1.00 | 5.75 | +3.161 | +0.028 |
| `ihp-sg13g2.nom.magic.rules` | 37.10 | 2.67 | 30.18 | +0.017 | +0.046 |
| `ihp-sg13g2.min.magic.rules` | 32.63 | 2.35 | 26.66 | +0.616 | +0.045 |
| `ihp-sg13g2.max.magic.rules` | 41.29 | 2.97 | 33.40 | -0.546 | +0.045 |
| 建议的 min：patterns × 0.87 | 12.09 | 0.87 | 5.00 | +3.390 | +0.017 |
| 建议的 max：patterns × 1.11 | 15.42 | 1.11 | 6.38 | +2.961 | +0.037 |

- 逐根线比（总电容超过 2 fF 的 1758 根）：magic nom 是 patterns 的 2.75 倍（中位数），范围 1.3～3.5 倍。
- **patterns 不在 magic 的 min 和 max 之间：** 4606 根线里有 4604 根比 magic 的 min 还小。
- 电阻两套一样：LibreLane 从 LEF 取电阻，用的是工艺文件里的最大值，对 setup 偏严。

**哪套对：** 用 PDK 自己的 `sg13g2_typ.itf`（层厚、介电常数）写了一个二维场求解，算最小宽度的线、两边各有一根邻线时的总电容。

| Metal2，下面是 Metal1，间距 | 场求解（fF/µm） | patterns | magic nom |
| --- | --- | --- | --- |
| 0.21 µm | 0.270 | 0.270 | 0.965 |
| 0.42 µm | 0.174 | 0.176 | 0.486 |
| 0.63 µm | 0.144 | 0.144 | 0.350 |
| 1.05 µm | 0.123 | 0.124 | 0.255 |

16 种情况里，patterns 和场求解差 −7%～+4%，magic 是 1.65～3.6 倍。全部数据在 `reports/rcx/fieldsolve2d.txt`。来源也说得通：PDK 的 `config.tcl` 注释里，patterns 写的是用商业参考提取工具生成的，magic 那几份写的是用开源工具生成的，“觉得运气好就试试”。

**0.87 和 1.11 怎么来的：** magic 三份规则之间的比例，取最小和最大的一档。PDK 的 min、max ITF 介电常数只差 ±2.4%，这个范围比它宽。规则文件由 `scripts/make_rcx_rules.py` 生成，放在 `flow/rcx/`，PDK 原件没有动。场求解只算了 Metal2 和 Metal3 的平行线，没有算交叉线和 Metal4、Metal5。

**布局时估算用的线参数：**

| 层 | 布线长度（mm） | 规格表（fF/µm） | 建议的 min / nom / max | magic 的 min / nom / max |
| --- | --- | --- | --- | --- |
| Metal2 | 25.5 | 0.189 | 0.151 / 0.174 / 0.193 | 0.427 / 0.482 / 0.536 |
| Metal3 | 23.8 | 0.188 | 0.128 / 0.147 / 0.163 | 0.318 / 0.368 / 0.410 |
| Metal4 | 7.0 | 0.190 | 0.116 / 0.133 / 0.148 | 0.323 / 0.363 / 0.403 |
| Metal5 | 0.9 | 0.165 | 0.116 / 0.133 / 0.148 | 0.326 / 0.358 / 0.398 |

规格表和建议的 max 接近（Metal2 几乎相同，上面几层大 12%～29%），稍微偏严。选 1 的话建议不换。选 2 就必须换，否则估算差一倍多。

## 单元名

| 角色 | 单元 |
| --- | --- |
| 触发器 | `DFFQX1`（其他触发器、latch、时钟门控都禁用） |
| 输入驱动（含 `clk`） | `BUFX4/Y`；输出负载 33.442 fF |
| 综合插的缓冲器 | `BUFX2` |
| 接 1、接 0 | `TIEHI/Y`、`TIELO/Y` |
| 时钟树 | 根 `BUFX16`；其余 `BUFX16`、`BUFX12`、`BUFX8` |
| 保持时间缓冲器 | 工具选的都是 `BUFX3` |
| 天线二极管 | `ANTENNA2/A` |
| 阱接触、行两端 | `WELLTAP`，间距 33 µm |
| 填充 | `FILLER16/8/4/2/1`；去耦 `DECAP32/16/8/4` |

禁用名单在 `flow/ez130_exclude.cells`，照你 SoC 的名单。

## 给 N = 8 的提醒

- **保持缓冲器很多，N = 8 也会这样。** N = 2 有 1242 个修时序的缓冲器，占单元面积 17.7%。原因是 EZ130 快，而保持检查固定扣 0.25 ns 不确定度。v0 在 sky130 上也是同样的约束：N = 2 是 741 个、16%，N = 8 涨到 27124 个、27%。照这个趋势，v1 的 N = 8 大约也要三成面积。你的 SoC 保持用的不确定度是 0.05 ns。要不要改是签核定义的事，这里只给数据。
- **hold 只剩 0.017 ns。** N = 8 可能要把修保持的余量调大一点。
- **累加器的加法器被改写成了逐位进位**，最差路径上串了 17 个 `AND3BX1`。你的 SoC 碰到过同样的事。N = 2 不挡，第 1 步筛选综合策略时要处理。

## 文件

| 内容 | 位置 |
| --- | --- |
| 配置、约束、签核入口 | `flow/ez130.json`、`flow/n2.json`、`flow/ez130.sdc`、`flow/run.sh`、`flow/signoff.sh` |
| 判决和原始报告 | `reports/n2/` |
| 反例脚本和结果 | `flow/neg/`、`reports/neg/` |
| 提取规则对照 | `reports/rcx/`；用 magic 签核的两次：`reports/n2_magic/`、`reports/n2m/` |
| 等价、门级仿真 | `reports/formal/`、`reports/gls/`，日志开头有网表的 sha256 |
| 填充后的 GDS | `gds/n2/pe_array.filled.gds.gz` |

## 没验证到的

- min、max 的 0.87 和 1.11 没有硅片数据支持，只是用 PDK 现有文件推出来的。
- 填充金属和天线二极管的寄生不在时序里。
- 只跑了 N = 2。面积、拥塞、时钟树在 N = 8 上会不一样。

## 补做（规格 v1.2，2026-12-29）

按提交 `6a84ba6` 做，RTL 仍是 `7a300d0`。上面各节是第一次交的内容，没有改；提取系数和签核结果以这一节为准。`flow/rcx/` 里现在是新系数的规则，第一次用的在提交 `7c580b7`。

**结论：新系数（0.85 / 1.16）下每一项都是 0。最差 setup +2.869 ns，最差 hold +0.016 ns，和你们估的一样。hold 不确定度改成 0.10 ns，修保持的缓冲器从 1005 个降到 29 个。**

### 1. 按新系数重做提取和签核

版图没有重新布线：从第一次那次运行的提取步骤（第 56 步）接着跑，后面的检查全部重做。规则文件由 `scripts/make_rcx_rules.py` 生成，线间和对地电容都乘 0.85（min）和 1.16（max），电阻和间距不变。布局用的线参数没有换，magic 三份没有用。

签核脚本的判决：`SIGNOFF CLEAN`。

| 类 | 项 | 0.87 / 1.11 | 0.85 / 1.16 | 上限 | 过没过 |
| --- | --- | --- | --- | --- | --- |
| 时序 | setup 最差 | 2.961 | 2.869 | ≥ 0 ns | 过 |
| 时序 | hold 最差 | 0.017 | 0.016 | ≥ 0 ns | 过 |
| 时序 | 没有约束的端点 | 0 | 0 | 0 | 过 |
| 时序 | 没有时钟的触发器 | 0 | 0 | 0 | 过 |
| 时序 | 没有输入延迟的输入口 | 0 | 0 | 0 | 过 |
| 时序 | 没有寄生参数的线 | 0 | 0 | 0 | 过 |
| 时钟 | skew 最差 | 0.033 | 0.034 | ≤ 0.5 ns | 过 |
| 时钟 | 没有时钟到达时间的触发器 | 0 | 0 | 0 | 过 |
| 电气 | max slew（数据 1.0 / 时钟 0.60 ns） | 0 | 0 | 0 | 过 |
| 电气 | max cap（单元库上限） | 0 | 0 | 0 | 过 |
| 版图 | 布线 DRC | 0 | 0 | 0 | 过 |
| 版图 | Magic DRC | 0 | 0 | 0 | 过 |
| 版图 | 非法重叠 | 0 | 0 | 0 | 过 |
| 版图 | 两份 GDS 的 XOR | 0 | 0 | 0 | 过 |
| 版图 | 天线（布线工具） | 0 | 0 | 0 | 过 |
| 连接 | 电源网断开（LibreLane） | 0 | 0 | 0 | 过 |
| 连接 | 关键脚悬空 | 0 | 0 | 0 | 过 |
| 综合 | 没映射的单元 | 0 | 0 | 0 | 过 |
| 综合 | 综合检查错误 | 0 | 0 | 0 | 过 |
| 综合 | lint 警告和错误（含没有驱动的线） | 0 | 0 | 0 | 过 |
| 综合 | latch | 0 | 0 | 0 | 过 |
| 连接 | 电源网断开（最终版图） | 0 | 0 | 0 | 过 |
| 版图 | 填充前后除填充层外的差别 | 0 | 0 | 0 | 过 |
| 版图 | KLayout DRC 主规则（含推荐规则） | 0 | 0 | 0 | 过 |
| 版图 | KLayout DRC maximal（含推荐规则） | 0 | 0 | 0 | 过 |
| 版图 | KLayout 宽线间距补查 | 0 | 0 | 0 | 过 |
| 版图 | 密度 | 0 | 0 | 0 | 过 |
| 版图 | 天线（KLayout） | 0 | 0 | 0 | 过 |
| 版图 | 没跑到的 KLayout 规则 | 0 | 0 | 0 | 过 |
| 连接 | LVS | 0 | 0 | 0 | 过 |
| 流程 | LibreLane 退出码 | 0 | 0 | 0 | 过 |

9 个 corner：

| corner | setup 最差（ns） | hold 最差（ns） | 原始 skew（ns） | max slew | max cap |
| --- | --- | --- | --- | --- | --- |
| min_ss_1p08v_125c | +3.423 | +0.394 | 0.027 | 0 | 0 |
| min_tt_1p20v_25c | +5.840 | +0.153 | 0.020 | 0 | 0 |
| min_ff_1p32v_m40c | +6.683 | +0.016 | 0.018 | 0 | 0 |
| nom_ss_1p08v_125c | +3.161 | +0.424 | 0.031 | 0 | 0 |
| nom_tt_1p20v_25c | +5.675 | +0.172 | 0.023 | 0 | 0 |
| nom_ff_1p32v_m40c | +6.620 | +0.028 | 0.019 | 0 | 0 |
| max_ss_1p08v_125c | +2.869 | +0.449 | 0.034 | 0 | 0 |
| max_tt_1p20v_25c | +5.497 | +0.192 | 0.026 | 0 | 0 |
| max_ff_1p32v_m40c | +6.553 | +0.041 | 0.021 | 0 | 0 |

原始报告在 `reports/n2_v12/`。版图没变，所以第一次的反例、形式等价和门级仿真没有重跑。

### 2. 保持试跑（只记录，不是签核结果）

布局布线和签核的 hold 不确定度都改成 0.10 ns，setup 仍是 0.25 ns，N = 2 从头跑一次全流程。两边的综合网表逐字节相同（只差文件头和源码行号注释），都用新系数提取。约束是 `flow/ez130_h10.sdc`，配置是 `flow/n2_h10.json`。

| 项 | hold 0.25 ns（现在的签核标准） | hold 0.10 ns（试跑） |
| --- | --- | --- |
| 修保持插的缓冲器（个，布局后 + 全局布线后） | 1002 + 3 | 29 |
| 修时序的缓冲器，全部（个） | 1242 | 266 |
| 修时序的缓冲器面积（µm²） | 7048 | 1538 |
| 单元总面积（µm²） | 39890 | 34380 |
| 修时序的缓冲器占单元面积 | 17.7% | 4.5% |
| 最差 setup（ns） | +2.869（max_ss_1p08v_125c） | +3.306（max_ss_1p08v_125c） |
| 最差 hold（ns，已扣各自的不确定度） | +0.016（min_ff_1p32v_m40c） | +0.035（min_ff_1p32v_m40c） |
| 最差 skew（ns） | 0.034 | 0.029 |
| 9 个 corner 的 slew / cap 违例 | 0 / 0 | 0 / 0 |

怎么看这张表：

- **省下的几乎都是修保持的缓冲器。** 单元总面积少 5511 µm²（13.8%），线长从 86.3 mm 降到 76.1 mm，最差 setup 也好了 0.44 ns，因为数据路径上少了这些缓冲器。
- **真正的保持余量变小。** 把不确定度加回去，最差的保持余量从 0.266 ns 变成 0.135 ns。这部分要盖住时序模型里没算的东西，比如填充金属的寄生。±5% 降额和实际时钟 skew 已经另外算了，两边都有。
- **0.10 的版图不能按 0.25 签核。** 用 0.25 ns 去判，6 个 corner 的保持是负的，最差 −0.115 ns。所以要在第 2 步布局布线之前定，定了再改要重跑。
- **N = 8 能省多少还不知道。** N = 2 的时钟树很小，skew 只有 0.03 ns；N = 8 的时钟树更长，要修的保持会多一些。
- 参考：你的 SoC 布局布线用的是 0.05 ns（`asic/pnr/common.tcl`）。

原始报告在 `reports/n2_h10/`。这次没有做 KLayout 签核和 LVS 复查，因为只用来比较。
