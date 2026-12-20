# PE v1 流程问题与决策记录

用户要求：碰到问题就记录；整个流程无人协助，规格没写清楚的地方自己做决定并写明理由。规格正文没有改，需要改的地方汇总在 RESULTS_v1.md 第 8 节。

格式与 v0 相同：现象 → 原因 → 处理（或待定）。

## 环境

1. **项目共享目录仍然挂不进 Docker 容器**（同 v0 ISSUES 第 1 条）
   - 处理：在本地 /home/user/work/pe1 工作，v0 的 tb/、scripts/、formal/ 从 /mnt/project-files/npu-pe-v0/ 复制过来改，结束时把交付物复制回 /mnt/project-files/npu-pe-v1/。v0 目录在，没有从头重写。

2. **云端容器被回收过，镜像重新拉取**
   - hpretl/iic-osic-tools:latest 重新拉了一遍（约 17 GB），先 `sudo dockerd` 起 Docker。核对过版本和 v0 一样：LibreLane 3.1.0.dev8、Yosys 0.71（内置 slang）。另外 Icarus 14.0（devel）、Verilator 5.054、cocotb 2.1.0。

## 第 1 步：综合策略

3. **v0 主表实际用的 SYNTH_STRATEGY 是 DELAY 4**
   - 核对：v0 reports/ 下 25 个全流程运行的 resolved.json，除了 a15、a20 两个显式写了 AREA 0 的对照运行，全部是 `"SYNTH_STRATEGY": "DELAY 4"`；主表那几个（p10～p30）的 config 里没写这个变量，所以是默认值。
   - 再查 LibreLane 3.1.0.dev8 源码（librelane/steps/pyosys.py）：`SYNTH_STRATEGY` 的 `default="DELAY 4"`。老 OpenLane 文档里的 AREA 0 默认值对 LibreLane 3.1 不适用。
   - 处理：v1 的所有配置都显式写 `"SYNTH_STRATEGY": "DELAY 4"`，并在每次运行的 resolved.json 里核对（summarize_v1.py 会打印出来），全部是 DELAY 4。

## 第 2 步：复位代价

4. **按规格的方法重测：acc 复位只多 0.2%，决定给 acc 加复位**
   - 方法：三个版本（rtl_var/noreset、accrst、allrst）都单独综合 `pe`，DELAY 4，同一个 LibreLane 版本和配置，CLOCK_PERIOD 从 9 到 16 ns 每 1 ns 一点再加 20 ns。
   - 结果：不复位 6418.7 µm²，acc 复位 6432.4 µm²（+0.21%），全部复位 6618.8 µm²（+3.1%）。9～20 ns 九个点的综合网表逐字节相同，所以这个结果不是周期带来的噪声。
   - 为什么这么小：DELAY 4 把不复位版的 acc 映射成 32 个带使能的 edfxtp_1（每个 30.0 µm²）；加了复位后 sky130 没有“同步复位 + 使能”的触发器，32 个 acc 都变成 dfxtp_1（每个 20.0 µm²），使能和复位做进组合逻辑。触发器面积少了 321.6 µm²，组合逻辑多了约 335 µm²，几乎抵消。
   - 处理：差距在 5% 以内，按规格给 acc 加同步复位（rtl/pe.sv = rtl_var/accrst/pe.sv）。门级验收按“acc 复位时 T1～T10 全过”执行。

5. **同样的比较放在 pe_wrap 里做，结论会反过来；acc 复位版的签核频率也低一档**（规格的判断规则只看单独综合，这里记下来供 NPU 规格参考）
   - 在 pe_wrap 里综合（DELAY 4、10 ns，扣掉 wrapper 的 18 个触发器）：不复位 5962 µm²，acc 复位 6624 µm²（+11.1%），全部复位 6490 µm²（+8.9%）。不复位版和 v0 的 2 级流水（5962）一样。
   - 后端：不复位版用调参流程 9 ns、10 ns 都签核干净（nt9、nt10）；acc 复位版调参流程 9～12 ns 都不干净，默认流程最小干净周期是 10 ns。
   - 9 ns 时两个版本的关键路径（max_ss）：不复位版乘法级余量 +0.052 ns、累加级 +0.247 ns；acc 复位版乘法级 −0.485 ns、累加级 −0.363 ns。乘法级的 RTL 两版完全一样也慢了，说明差别主要来自 ABC 对整个网表给出了不同结果（pe_wrap 里多了 11% 面积、更多单元、更高的布局利用率），而不只是 acc 前面那一级复位选择。
   - 后续对照：把芯片放到 130×130，acc 复位版调参流程 9 ns 也干净（第 12 条）；acc 复位版改用 AREA 3 综合，120×120 里调参流程 9 ns 也干净（第 19 条）。所以“低一档”不是复位逻辑本身的延迟，而是 DELAY 4 在 pe_wrap 里给出的网表偏大、把 120×120 的芯片挤满了。
   - 处理：按规格的规则给 acc 加了复位。acc 复位的真实代价取决于综合上下文（单独综合 +0.2%，放进 wrapper +11%）。建议 NPU 规格在阵列级（8×8 一起综合）再比一次，并把签核频率也纳入判断。

## RTL 与测试台

6. **v1 RTL 按规格参考代码写，只加了 acc 复位**
   - `prod_q` 16 位、`prod_ext` 显式复制符号位、第 2 级直接用 `en_out` / `clr_out`。acc 复位写成 `if (!rst_n) acc <= '0; else if (en_out) ...`，复位优先于使能：复位期间 en_out 可能还是上一拍留下的 1，复位必须赢。
   - `verilator --lint-only -Wall` 对 pe、pe_wrap 和三个复位变体都是零 warning，规格参考代码本身（不复位版）也是零 warning。v0 ISSUES 第 3 条的 WIDTHEXPAND 问题在 v1 写法下不再出现。
   - Yosys 综合日志里没有 latch（latch.rpt 为空，stat 里没有 dlx/dlatch 单元）。

7. **测试台改动**
   - golden.py：默认 2 级流水、acc 复位；第 2 级用上一拍的 (en, clr, prod) 计算，和 en_out/clr_out 对齐。pipe=1 保留 v0 行为。另加 MergeStage 给可选的 carry-save 版本用（acc 晚 1 拍）。
   - test_pe.py：T1 在 acc 复位时也检查 acc = 0；T2 加了显式时延检查（输入后第 1 拍 acc 不变、第 2 拍才更新）；idle 至少等 LAT − 1 拍，保证 carry-save 版本和 pe_wrap 也能用同一套用例。
   - pe_wrap 模型的上电处理：wrapper 的输入寄存器还是 X 时，只把 PE 的复位寄存器（en_out、clr_out、acc）置成确定值，其余仍按 X 处理不比较。

8. **用故意改错的 RTL 检验测试台**（tb/mutants/）
   - 乘法当 unsigned：7 个用例失败；en = 0 时 clr 仍装载：3 个失败；乘积零扩展：7 个失败；另加一个 v1 特有的错误“第 2 级用 en_in / clr_in（和 prod_q 错一拍）”：9 个失败。每种都能抓到。
   - 形式检查也做了反向检验：用零扩展和错拍两个改错 RTL 去和正确网表比，`sat -tempinduct` 都在基础步找到反例（formal/lec_neg_m3.log、lec_neg_m4.log）。

## 网表验证

9. **形式等价**
   - 沿用 v0 的 `sat -tempinduct` 检查（formal/chk.v），加了 `ACCRST`：acc 复位后两边都是 0，所以从第一次复位起 acc 就要相等；另外保留 v0 的条件：从任意初始状态出发，装载一次之后 acc 永远相等，转发寄存器两拍后相等。
   - 主交付（默认流程 10 ns，d10）的综合网表和最终网表都证明通过；只综合的 pe_wrap 网表也通过。作为对照，不复位版 9 ns（nt9）的最终网表在不带 ACCRST 的条件下证明通过（门级仿真 9/10，T2 是 X 悲观，和 v0 一样），AREA 3 调参 9 ns（a3_t9）的最终网表证明通过（门级 10/10）。

10. **门级仿真：acc 复位后 T2 的 X 悲观问题消失**
    - Icarus + sky130_fd_sc_hd 功能模型（`-DFUNCTIONAL -DUNIT_DELAY=#1`），沿后 2 ns 采样。d10 的综合网表和最终网表都是 T1～T10 10/10，包括 10 万拍随机。
    - v0 ISSUES 第 8 条的现象（acc 上电为 X，门级 X 悲观传播导致 T2 失败）因为 acc 有了复位不再出现。

## 第 5 步：时钟扫描

11. **默认流程 9～15 ns 是同一个版图**
    - 现象：d9～d15 的综合网表一样（DELAY 4 的 ABC 结果和周期无关，同 v0 ISSUES 第 9 条），后端结果也一样：tt、ss、ff 的 setup WNS 正好随周期平移 1 ns，布局后单元面积都是 8550.7 µm²。d16 后端略有不同（WNS 少 0.06 ns）。
    - 影响：默认流程的扫描实际上只测了一个版图；“最小干净周期”在 9 和 10 ns 之间。

12. **调参流程在 9～12 ns 反而比默认流程差**（和 v0 相反）
    - 现象：默认流程 10 ns 干净（nom_ss +0.441，max_ss +0.241）；调参流程 10 ns max_ss −0.008，11、12 ns 都差约 0.36 ns，13 ns 才干净。
    - 原因（看报告得到）：调参流程的 resizer 按 1.0 ns 余量加缓冲、放大单元，timing repair 缓冲从 138 个（900 µm²）加到约 220 个（1500 µm²），利用率从 0.80 升到 0.86～0.90，总线长多 21%，关键路径上的单元从 15 级变成 19～22 级。在 120×120 µm 的固定芯片里，加的东西反而把线拉长了。
    - 为验证“是不是芯片太挤”，另跑了芯片 130×130 µm 的调参流程：10 ns 干净（max_ss +0.025 ns），9 ns 也干净（max_ss +0.008 ns，利用率 0.76）。所以 120×120 下调参流程变差主要是芯片太挤；同样的 RTL 用面积更小的 AREA 3 综合，在 120×120 里调参流程 9 ns 也干净（第 19 条）。
    - 处理：规格的签核频率取两组设置里最小的干净周期，所以签核周期是 10 ns（默认流程）。调参流程的最小干净周期 13 ns 也列在表里。

13. **ss corner 的 max slew 违例**（同 v0 ISSUES 第 11 条，规格的签核定义里没有这一项）
    - 默认流程 nom_ss 169 个、max_ss 191 个引脚；调参流程（`DESIGN_REPAIR_MAX_SLEW_PCT = 40`）降到 6～32 个。LibreLane 只给 warning，退出码仍为 0。
    - 处理：签核按规格定义判断，不算 slew；每次运行的 slew 违例数都写在 sweep_summary.csv 里。建议规格写明 slew 违例算不算签核。

14. **“签核干净”的具体判断方法**
    - 规格定义：nom 和 max 寄生下所有 corner 的 setup、hold 都干净，DRC、LVS 为 0，LibreLane 正常退出。我按 nom_tt、nom_ss、nom_ff、max_tt、max_ss、max_ff 六个 corner 判断 setup 和 hold，DRC 取 Magic 和 KLayout 两个都为 0，LVS 为 0，退出码为 0（scripts/summarize_v1.py 自动判断）。
    - min 寄生的三个 corner 和天线违例也都记录了：所有运行 hold 最差 ≥ 0.112 ns，天线违例都是 0；凡是 nom/max 干净的运行，min 也干净。
    - 外推 fmax 只用同一次运行（同一网表）的 1 / (周期 − WNS)，和签核频率分开写。

15. **布局利用率偏高**
    - 规格固定 DIE_AREA 120 × 120 µm（沿用 v0）。v1 的 acc 复位版在 pe_wrap 里综合面积比 v0 大约 11%，布局后单元面积 8551 µm²（默认）到 9585 µm²（调参 9 ns），利用率 0.80～0.90，详细布线时间也明显变长。没有改芯片尺寸，只另跑了 130×130 的对照（第 12 条）。

16. **关键路径：两级几乎一样长**
    - 默认流程 10 ns、nom_ss：累加级（acc[1] → acc[31]）余量 0.441 ns，乘法级（b_q[4] → prod_q[14]）余量 0.448 ns，只差 7 ps。所以单独把累加器做快（carry-save）提不了多少签核频率，除非乘法器也再切一级。
    - v0 的 path_breakdown.py 是按单条路径拆乘法器和加法器的，2 级流水后每条路径只属于一级，所以新写了 scripts/path_stages.py：按起点和终点寄存器把路径归到乘法级、累加级、转发三类，分别给出最差余量和组成。v0 的脚本也一并保留。

## 第 6 步：SRAM 宏

17. **sky130 SRAM 宏的 lib 只能当粗略参考**
    - PDK（open_pdks 18519922）里的 sky130_sram_macros 有 4 个宏。三个 `sky130_sram_*kbyte_1rw1r_*` 只有一个 lib：TT、1.8 V、25 °C。老的 `sram_1rw1r_32_256_8_sky130` 有 8 个 lib（文件名标了 FF、SS、TT 1.7/1.8/1.9 V、0/25/100 °C），但文件里的 operating_conditions 除了电压和温度外 process 都写 1.0，SS 和 FF 两个文件里写的也是 25 °C。
    - dout 的时序类型是 `falling_edge`：数据在时钟下降沿之后出来，所以在一个上升沿到上升沿的周期里，读数据可用的时间是半个周期加上 clk→dout。
    - 数值看起来是解析模型：clk→dout 只有 0.34～0.53 ns（TT 25 °C），`minimum_period` 是 1.79～1.96 ns（对应 500 MHz 以上）；老宏 100 °C 的 lib 比 25 °C 慢 13 倍（clk→dout 5.9～7.8 ns，minimum_period 1.57 ns 对 0.12 ns）。这些数和同一个工艺下标准单元的速度不在一个量级上，不能用来给系统频率签核。
    - 处理：数值原样记在 RESULTS 第 6 节；“SRAM 访问时间是否成为系统频率上限”这个问题，单靠这些 lib 回答不了，没有 ss corner 也没法做签核 STA。建议 NPU 规格写明需要 SPICE 级的读时序或实测数据。

## 第 7 步：可选实验

18. **carry-save 累加器**
    - rtl_var/csa：acc 存成 sum/carry 两组寄存器，每拍只过一层 3:2 压缩；第 3 级 `acc <= acc_s + acc_c` 合并输出，acc 晚 1 拍。T1～T10 RTL 全过（pe 和 pe_wrap）。
    - 综合面积（单独综合 pe，DELAY 4）：9458 µm²，比 v1 的 6432 多 47%（多 63 个触发器加一组 3:2 压缩器和合并加法器）。放不进 120×120，后端用 140×140 跑。
    - 后端（调参流程，140×140）：10 ns 干净（max_ss +0.156 ns）；9 ns 不干净，max_ss −0.101 ns，卡在乘法级（b_q[4] → prod_q[14]），累加/合并级还有 +0.096 ns；8 ns max_ss −0.529 ns。
    - 结论：累加环确实变短了，但签核频率由乘法级决定，没有提升，面积多 36%～47%。和第 16 条一致：要提频得把乘法器也切开。

19. **SynthesisExploration**
    - LibreLane 的 SynthesisExploration 流程把 DEFAULT 和 9 种策略在 pe_wrap、10 ns 下各综合一遍，只做布局前 STA（nom_tt/ss/ff、理想时钟）。AREA 3 的余量 2.091 ns 和 DELAY 4 的 2.098 ns 几乎一样，面积小 23%（5396 对 6984 µm²）。
    - 布局前的数不可靠，所以挑了 AREA 3 和余量第三好的 DELAY 2 跑全流程：AREA 3 默认流程 10 ns 干净、调参流程 9 ns 干净（111.1 MHz，120×120 芯片，利用率 0.67）；DELAY 2 默认流程 10 ns 反而差 0.8 ns。a3_t9 的最终网表形式等价证明通过、门级仿真 10/10。
    - 处理：规格要求 DELAY 系列，本轮签核频率仍按 DELAY 4 报；AREA 3 的结果单独列出，建议 NPU 规格采用或并列。这也说明 DELAY 4 在 120×120 里慢，一部分原因是它的网表大、把芯片挤满了。

## 其他

20. **规格之外我加的东西**
    - rtl_var/：三个复位变体、carry-save 变体；tb/mutants/：四个改错 RTL；flow/synth_rst/：复位代价的单独综合；flow/parts/：面积占比用的子模块综合；scripts/：summarize_v1.py、path_stages.py、synth_area.py、sram_lib.py。

## 决策汇总（用户不参与时我自己定的）

| 问题 | 决定 | 理由 |
| --- | --- | --- |
| acc 是否复位 | 复位 | 按规格规则：单独综合 pe、DELAY 4，acc 复位只多 0.21%（< 5%）；pe_wrap 里 +11% 和签核频率低一档的情况记在第 5 条 |
| 复位与使能的优先级 | 复位优先 | 复位期间 en_out 可能是旧值 1，必须保证 acc 清零 |
| 综合策略 | 显式写 DELAY 4 | 规格要求 DELAY 系列；和 v0 主表、LibreLane 默认值一致 |
| “签核干净”用哪些 corner | nom、max 各三个 corner 的 setup 和 hold；min 和天线另记 | 规格定义写的是 nom 和 max 寄生 |
| 签核频率取哪组设置 | 两组里最小的干净周期：默认流程 10 ns | 规格“取最小的干净周期”；调参流程在这个设计上更差 |
| 外推 fmax | 只用同一次运行的 1/(周期 − WNS)，单独一行标“参考” | 规格要求 |
| slew 违例 | 不计入签核，单独记录 | 规格定义里没有 |
| 门级仿真 | d10 的综合网表和最终网表都跑 | 规格验收要求两者 |
| 芯片尺寸 | 保持 120×120；另跑 130×130 对照 | 规格固定；对照只用来解释调参流程变差 |
| AREA 3 的结果 | 单独列出，不当成本轮签核 | 规格要求 DELAY 系列；AREA 3 面积小 24%、签核快一档，写进建议 |
| carry-save 版芯片尺寸 | 140×140 | 面积多 47%，120×120 放不下 |
