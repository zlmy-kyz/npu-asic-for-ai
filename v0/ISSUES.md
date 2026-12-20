# PE v0 流程问题与决策记录

用户要求：碰到问题就记录；整个流程无人协助，遇到规格没定的地方自己做决定并写明理由。

格式：现象 → 原因 → 处理（或待定）。

## 环境

1. **项目共享目录挂不进 Docker 容器**
   - 现象：把 /mnt/project-files 绑定挂载进 iic-osic-tools 容器后，容器里看不到文件。
   - 原因：该目录是 rclone FUSE 挂载，Docker 的 bind mount 不传播 FUSE 子挂载。
   - 处理：在本地 /home/user/work/pe 工作，结束时把交付物复制回 /mnt/project-files/npu-pe-v0/。

2. **slang 支持**
   - 规格要求先确认 `read_slang`。结果：Yosys 0.71 已内置 slang 插件，`help read_slang` 正常；LibreLane 3.1 用 `"USE_SLANG": true` 直接读 .sv，第一次全流程就通过，不需要退回 .v。
   - 规格第 0 步“先用最小 .sv 跑通 LibreLane”：直接用 pe_wrap 跑通，省掉了单独的最小文件。

## RTL 与 lint

3. **规格参考代码过不了 `verilator --lint-only -Wall`**
   - 现象：`logic signed [2*DW-1:0] prod;` 时，`clr_in ? prod : acc + prod` 报两个 WIDTHEXPAND（16 位扩到 32 位）。
   - 处理（主会话提议、用户同意）：`prod` 直接声明成 AW 位，`assign prod = a_in * b_in;`。两个操作数都是 signed，表达式按 32 位有符号求值，符号扩展正确。改后 pe.sv、pe_wrap.sv lint 零 warning。
   - 说明：`a_in * b_in` 本身不报（8+8=16 位刚好）。

## 验证

4. **规格要求门级仿真也用 Verilator，做不到**
   - 原因：sky130 单元模型含 UDP 和 specify 块，Verilator 不支持；Verilator 是二值仿真，看不到 X。
   - 处理（用户同意）：RTL 仿真 Verilator + cocotb；门级仿真 Icarus 14 + sky130_fd_sc_hd 功能模型（`-DFUNCTIONAL -DUNIT_DELAY=#1`）。

5. **T8 用例的前提**
   - acc 没有预置端口，要“接近 2³¹−1”只能真的累加：1 次装载 + 131070 次 (−128)×(−128)，得到 2³¹−16384，再加 127×127 = 2147483393，再加 16384 越过上限回绕，然后再往下越过 −2³¹ 回绕一次。
   - 测试台用“保持输入、只在末尾比对”的快速路径跑这 13 万拍。

6. **测试台自身的两个 bug（已修）**
   - T8 最后一个期望值我手算时忘了回绕（黄金模型是对的，RTL 和模型逐拍一致）。
   - 门级仿真第一次 10 个全挂：功能模型里每个触发器有 1 ns（`UNIT_DELAY`）clk→Q 延迟，而测试台在时钟沿当下采样，读到的是旧值。改为沿后 2 ns 采样，RTL 和门级都适用。

7. **测试台有效性检查**
   - 用 3 个故意改错的 RTL 跑一遍：乘法当 unsigned、en=0 时 clr 仍装载、乘积零扩展。分别有 7、3、7 个用例失败，说明用例能抓到这些错误。

8. **门级仿真 T2 失败：acc 初值 X 的悲观传播**（规格里预见到的情况）
   - 现象：LibreLane 输出的 pe_wrap 网表（综合网表和最终网表都一样）跑门级仿真，T2 失败：clr=1 装载 −7×9 后，acc 有 8 位仍是 X。其余 9 个用例通过（T2 之后 acc 已经有确定值）。
   - 单独综合 `pe` 得到的网表却 10/10 通过，说明 X 能不能被“洗掉”取决于 ABC 生成的门级结构，不稳定。
   - 原因：acc 不复位，上电为 X。clr=1 时真实电路里 acc 的旧值不影响结果，但门级 X 传播是悲观的（比如异或类结构里 X 和 X 不会相消），于是 X 漏进了新值。
   - 证明是仿真悲观而不是网表错误：用 Yosys `sat -tempinduct` 做了形式检查（formal/），从**任意 0/1 初始状态**出发，只要装载过一次，最终网表的 acc 和 RTL 永远相等，转发寄存器两拍后也相等。综合网表和最终网表都证明通过。
   - 处理：按规格“门级仿真中 X 传播带来麻烦，可改为全部复位”，做了 acc 复位版和全复位版的对比（见结果），决定写在报告里。

9. **时钟周期从 30 ns 到 15 ns，网表完全一样**
   - 现象：30/25/20/15 ns 四次全流程的综合面积、单元数、最终网表逐字节相同，WNS 正好随周期平移。
   - 原因：LibreLane 默认 `SYNTH_STRATEGY = DELAY 4`，在这些周期下 ABC 结果与周期无关；后端只在有违例时才修时序。
   - 影响：规格里“每个周期跑一遍完整流程”在宽松区间没有信息量，真正有用的是边界附近。

10. **默认流程在 ss corner 收不住时序**
    - 现象：14 ns 时 tt 余量 6.45 ns，ss 却 −0.38 ns；放置后的 resizer 报“没有 setup 违例”，没做任何修复。
    - 原因：resizer 用的是布线前的估算寄生参数，比布线后 RCX 乐观，而默认 setup 余量只有 0.05 ns；布线后的 resizer（`RUN_POST_GRT_RESIZER_TIMING`）默认关闭。
    - 处理：保留默认流程的结果作为“基线”，另跑一组调过参数的（`PL_RESIZER_SETUP_SLACK_MARGIN = 1.0`、`GRT_RESIZER_SETUP_SLACK_MARGIN = 0.5`、打开布线后 resizer），两组 fmax 都报告。

11. **ss corner 有 max slew 违例（不影响 setup/hold）**
    - 现象：所有周期在 ss corner 都有约 64 个引脚 slew 0.76–0.81 ns，超过 0.75 ns 限制。tt/ff 为 0。
    - 原因：design repair 只按默认 corner（tt）加 20% 余量修 slew，ss 下单元更慢，超出一点。
    - 处理：调参组把 `DESIGN_REPAIR_MAX_SLEW_PCT` 提到 40，另跑一次 20 ns 单独验证这个改法（p20s）。

12. **综合策略对面积影响很大**
    - 只综合 `pe`（20 ns）：`DELAY 4` 6310 µm²、762 个单元；`AREA 0` 4249 µm²、449 个单元，小 33%。
    - 规格没指定策略。决定：主表用 LibreLane 默认（DELAY 4），另跑 AREA 0 的全流程看它的 fmax，供 8×8 估算时选。

13. **综合面积有 ±5% 左右的“噪声”**
    - 同一个 PE：单独综合 `pe` 是 6310 µm²，在 pe_wrap 里综合后扣掉 wrapper 的 18 个触发器是 5931 µm²。ABC 对输入时序环境敏感。比较变体时要看趋势，不能看个位数百分比。

14. **把乘法器拆成子模块来量关键路径，没成功**
    - 做法：rtl_var/split 把乘法器写成 `pe_mul` 子模块，LibreLane 设 `SYNTH_KEEP_HIERARCHY_MODULES = ["pe_mul"]` 和 slang `--keep-hierarchy`。
    - 结果：网表里仍只有一个模块（层次在读入或综合时被展开了），但 ABC 结果不同，ss 路径从 14.38 ns 变成 18.84 ns。
    - 处理：放弃这个办法，改用逻辑锥分类在原网表上拆路径（scripts/path_breakdown.py）。面积占比用单独综合的子模块得到。这也说明同一个功能换种写法，ABC 结果能差 30%。

15. **ss slew 违例的修法有代价**
    - p20s（`DESIGN_REPAIR_MAX_SLEW_PCT = 40`）：ss slew 违例从 64 降到 0，但布局后单元面积从 7498 涨到 8024 µm²（+7%），ss WNS 从 5.62 掉到 4.02 ns。
    - 决定：主表（默认流程）保留这些小 slew 违例，只记录；调参组用 40% 的设置。

16. **关于“ss fmax”的定义，我做的选择**
    - LibreLane 报 min/nom/max 三种寄生的 ss。规格没说用哪个。主表用 nom_ss，括号里给 max_ss。
    - “签核干净”的 v0 GDS 取 15 ns（所有 corner、所有检查都过，LibreLane 正常退出）。调参 13 ns 版本 nom_ss 过、max_ss 差 0.094 ns，LibreLane 因 max_ss setup 违例返回非零，GDS 也一并交付。
    - fmax 用规格给的 1/(周期 − WNS) 估算，且只用同一网表的结果。

17. **其他小问题**
    - 一条在容器里删除临时仿真目录的命令被安全检查拦下；没有绕过，改成每次仿真用独立的构建目录。tb/ 下可能残留 sim_build，可随时删。
    - 排队脚本的 pgrep 模式写错，第三批调参运行提前开始，和第二批同时跑了 4 个，只是变慢，不影响结果。
    - LibreLane 在有 setup 违例时返回码为 2，但仍会写出 GDS 和全部报告，扫频时这是预期行为。

## 决策汇总（用户不参与时我自己定的）

| 问题 | 决定 | 理由 |
| --- | --- | --- |
| 门级仿真工具 | Icarus + sky130 功能模型 | Verilator 不支持单元 UDP |
| prod 位宽 | AW 位 | lint 零 warning |
| 芯片尺寸 | DIE_AREA 120×120 µm，PDN 间距 30 µm | 小 PE 用默认 PDN 放不下；利用率约 70% |
| 综合策略 | 主表 DELAY 4（默认），另报 AREA 0 | 规格没指定，两者差 30% 面积、45% 速度 |
| T2 门级失败 | 不改 v0；用形式验证证明网表正确；另做 acc 复位版（门级 10/10） | 规格允许改复位，但代价 +8% 面积，留给 NPU 规格决定 |
| fmax 用哪个 ss | nom_ss 为主，max_ss 括注 | 两者差约 0.2 ns |
| 后端调参 | 默认和调参两组都报 | 默认流程在 ss 不修时序，会低估 fmax |
| 可选 2 级流水 | 做了，按同样步骤 | 用户要求跑完整个计划 |
