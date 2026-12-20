# PE 规格 v1：INT8 output-stationary 处理单元

Dec 19, 2026 · @zlmyk

v1 根据 v0 在 sky130A 上的实测结果修订，v0 原文和实测结果见 v0 目录（npu-pe-v0）。主要变化：默认改为 2 级流水；乘积显式符号扩展；门级仿真改用 Icarus；明确签核频率的定义；时钟扫描改到边界附近。acc 是否复位，等用同一方法重测面积后再定。

## 概述

本规格定义 NPU 脉动阵列中的单个处理单元（PE）：每拍完成一次 INT8 × INT8 有符号乘加，结果累加在 PE 内部的 INT32 寄存器里。v1 默认采用 2 级流水：和 1 级相比面积几乎不变，单个 PE 的签核频率从 66.7 MHz 提到 100 MHz。

- 使用场景：N×N output-stationary 脉动阵列，第一版阵列计划为 8×8
- 工艺与流程：sky130A，标准单元库 sky130\_fd\_sc\_hd；IIC-OSIC-TOOLS 中的 LibreLane 3.1
- v1 交付物：通过验证的 RTL、测量用 wrapper、GDS、面积与时序数据表

**v0 实测结论**（2026-12-19，pe\_wrap，DELAY 4 综合）

| 版本 | PE 综合面积（µm²） | 签核周期（ns） | 签核频率（MHz） | 后端设置 |
| --- | --- | --- | --- | --- |
| 2 级流水（v1 采用） | 5962（+0.5%） | 10 | 100 | 调参流程 |
| 1 级流水（v0） | 5931 | 15 | 66.7 | 默认流程 |

“签核”指 nom 和 max 寄生下所有 corner 的 setup、hold 都干净，DRC、LVS 为 0，且 LibreLane 正常退出。v0 的 69.5 MHz（默认流程）和 77 MHz（调参后只过 nom\_ss）都是外推值，不算签核频率。按 v0 面积估算，8×8 阵列单元面积约 0.38 mm²，布局利用率约 70% 时约 0.54 mm²，比 SRAM 宏小得多，所以综合策略优先速度。

## 基本参数

| 项目 | 规格 |
| --- | --- |
| 运算 | INT8 × INT8 有符号乘法，INT32 有符号累加 |
| 数据流 | output-stationary：a 往右传，b 往下传，psum 留在 PE 的 acc 里 |
| 流水 | 2 级：上一级转发寄存器 → 乘法 → 乘积寄存器 `prod_q` → 加法与选择 → acc；PE 内部不对 a\_in、b\_in 再打拍 |
| 时钟 | 单时钟域，上升沿触发，无时钟门控 |
| 复位 | 同步复位，低有效（`rst_n`）；en\_out、clr\_out 必须复位，acc 是否复位待定（见“待定问题”） |
| 乘法器 | 直接写 `*`，由 Yosys 推断（v0 实测 Yosys 用 Booth 编码） |
| 综合策略 | DELAY 系列（v0 主表为 DELAY 4）；每次运行后在 resolved config 中核对实际生效的策略并记录 |
| 参数 | `DW = 8`（输入位宽），`AW = 32`（累加位宽） |
| RTL 语言 | SystemVerilog（.sv），只用保守子集，见“代码规范” |
| 每个 PE 的寄存器 | a\_out 8 位、b\_out 8 位、en\_out 1 位、clr\_out 1 位、prod\_q 16 位、acc 32 位，共 66 位 |
| 签核频率目标（单 PE） | 100 MHz（10 ns），sky130A 所有 corner |

## 端口定义

端口与 v0 完全相同。所有 `_out` 端口都直接由寄存器驱动，中间不经过组合逻辑。

| 端口 | 方向 | 位宽 | 类型 | 说明 |
| --- | --- | --- | --- | --- |
| `clk` | in | 1 | — | 时钟，上升沿 |
| `rst_n` | in | 1 | — | 同步复位，低有效 |
| `a_in` | in | DW | signed | 来自左边 PE 的 `a_out`，或左边界的 buffer |
| `b_in` | in | DW | signed | 来自上边 PE 的 `b_out`，或上边界的 buffer |
| `en_in` | in | 1 | — | 累加使能，跟着 a 一起从左边进入 |
| `clr_in` | in | 1 | — | 装载首个乘积，跟着 a 一起从左边进入 |
| `a_out` | out | DW | signed | `a_in` 打一拍，送给右边 PE |
| `b_out` | out | DW | signed | `b_in` 打一拍，送给下边 PE |
| `en_out` | out | 1 | — | `en_in` 打一拍，送给右边 PE，同时作为本 PE 第 2 级的使能 |
| `clr_out` | out | 1 | — | `clr_in` 打一拍，送给右边 PE，同时作为本 PE 第 2 级的装载信号 |
| `acc` | out | AW | signed | 累加结果，即 psum 寄存器 |

```systemverilog
module pe #(
  parameter int DW = 8,
  parameter int AW = 32
)(
  input  logic                 clk,
  input  logic                 rst_n,
  input  logic signed [DW-1:0] a_in,
  input  logic signed [DW-1:0] b_in,
  input  logic                 en_in,
  input  logic                 clr_in,
  output logic signed [DW-1:0] a_out,
  output logic signed [DW-1:0] b_out,
  output logic                 en_out,
  output logic                 clr_out,
  output logic signed [AW-1:0] acc
);
```

## 功能行为

乘加分两拍完成：第 1 拍算乘积并存入 `prod_q`，第 2 拍按下表更新 acc。第 2 拍的控制信号直接用 `en_out`、`clr_out`：它们就是 en\_in、clr\_in 打一拍后的值，正好和 `prod_q` 对齐，不必另设寄存器。

**acc 更新规则**

| `en_out` | `clr_out` | 下一拍 acc | 用途 |
| --- | --- | --- | --- |
| 0 | x | acc（保持） | 空拍或本 PE 尚未收到数据；此时 clr 被忽略 |
| 1 | 1 | prod\_q | 新输出块的第一项：直接装载，丢弃旧 psum |
| 1 | 0 | acc + prod\_q | 正常累加 |

**转发寄存器**：`a_out`、`b_out`、`en_out`、`clr_out` 每拍都更新为对应输入的值，不受 en 控制。数据必须一直往前流，en 只决定本 PE 自己加不加。

**时延**

- `prod_q`：输入到达后 1 拍更新
- acc：输入到达后 2 拍更新
- `a_out`、`b_out`、`en_out`、`clr_out`：等于对应输入延迟 1 拍，与流水级数无关，所以阵列斜着进入的节奏不变
- 阵列中 PE(i,j) 在第 i + j + k 拍收到第 k 项，在第 i + j + k + 1 拍把它加进 acc；N×N 阵列算一个 K 项输出块需要 K + 2(N−1) + 1 拍

参考实现：

```systemverilog
logic signed [2*DW-1:0] prod_q;    // 第 1 级：16 位乘积寄存器，不复位
logic signed [AW-1:0]   prod_ext;  // 显式符号扩展到 AW 位
assign prod_ext = {{(AW-2*DW){prod_q[2*DW-1]}}, prod_q};

always_ff @(posedge clk) begin
  a_out  <= a_in;
  b_out  <= b_in;
  prod_q <= a_in * b_in;
  if (!rst_n) begin
    en_out  <= 1'b0;
    clr_out <= 1'b0;
  end else begin
    en_out  <= en_in;
    clr_out <= clr_in;
  end
  if (en_out) acc <= clr_out ? prod_ext : acc + prod_ext;  // 第 2 级
end
```

## 数值规格

输入、乘积和累加全部按二进制补码有符号数处理；溢出时自然回绕，不做饱和。

- 输入范围：−128 ～ 127
- 乘积范围：−16256 ～ 16384，16 位有符号；最大绝对值出现在 (−128) × (−128) = 16384 = 2¹⁴
- 累加：16 位 `prod_q` 用复制符号位的方式显式扩展到 32 位后再相加
- 保证不溢出的累加项数：K < 2¹⁷ = 131072

```latex
K \cdot 2^{14} \le 2^{31} - 1 \;\Rightarrow\; K \le 131071
```

YOLO 类网络单层的 K 一般在几百到几千，远低于这个上限。

**有符号写法要求**：`a_in`、`b_in`、`prod_q`、`prod_ext`、`acc` 必须全部声明为 `signed`。表达式里只要有一个操作数是 unsigned，整个表达式就会按 unsigned 计算。部分选择（如 `a[7:0]`）和拼接的结果都是 unsigned，需要时用 `$signed()` 转回。`prod_q` 保持 16 位以节省触发器；把 16 位和 32 位直接相加会触发 Verilator 的 WIDTHEXPAND 警告（v0 实测），所以先显式扩展成 `prod_ext`。

## 复位与初始化

`en_out` 和 `clr_out` 必须复位；数据转发寄存器和 `prod_q` 不复位；acc 是否复位待重新测量后决定。

| 寄存器 | 复位 | 复位值 | 理由 |
| --- | --- | --- | --- |
| `en_out` | 是 | 0 | 上电后若为 1，本 PE 和右边 PE 都会把未知数据累加进去 |
| `clr_out` | 是 | 0 | 同上，避免误装载 |
| `a_out`、`b_out` | 否 | — | en = 0 时不会被使用，有效数据到达后自然覆盖 |
| `prod_q` | 否 | — | 只在 en\_out = 1 时被使用，此时已是有效乘积 |
| `acc` | 待定 | — | v0 不复位时门级仿真 T2 因 X 悲观传播失败（形式验证已证明网表正确）；加复位的面积代价待用同一方法重测 |

- 复位为同步复位，低有效，与 CPU 保持一致
- 仿真中不复位的寄存器在第一个有效数据到达前为 X，属于预期行为；testbench 只在 acc 被 clr 装载之后检查它的值
- 不复位的 acc 在门级仿真中可能因 X 悲观传播而失败，即使网表正确；是否出现取决于 ABC 生成的门级结构，不稳定。这种情况用形式等价检查确认（见“验证计划”）

## 阵列连接约定

PE 只和上下左右的相邻 PE 相连；只有最左一列和最上一行直接从 buffer 取数。

```systemverilog
assign a_in[i][j]   = (j == 0) ? a_edge[i]   : a_out[i][j-1];
assign b_in[i][j]   = (i == 0) ? b_edge[j]   : b_out[i-1][j];
assign en_in[i][j]  = (j == 0) ? en_edge[i]  : en_out[i][j-1];
assign clr_in[i][j] = (j == 0) ? clr_edge[i] : clr_out[i][j-1];
```

- 悬空端口：最右一列的 `a_out` 和最底一行的 `b_out` 不接，由综合工具删除；最右一列的 `en_out`、`clr_out` 仍用作本 PE 第 2 级的控制，不会被删除
- en、clr 只沿 a 的方向（往右）传递；b 方向因输入已经斜着进入，同一拍必然对齐，不需要再传一份

**边界注入时序**（一个输出块，共 K 项，从第 0 拍开始）

| 信号 | 注入位置 | 有效拍 | 值 |
| --- | --- | --- | --- |
| `a_edge[i]` | 第 i 行左边界 | 第 i + k 拍 | A\[i\]\[k\]，k = 0 ～ K−1 |
| `b_edge[j]` | 第 j 列上边界 | 第 j + k 拍 | B\[k\]\[j\]，k = 0 ～ K−1 |
| `en_edge[i]` | 第 i 行左边界 | 第 i ～ i + K−1 拍 | 1，其余拍为 0 |
| `clr_edge[i]` | 第 i 行左边界 | 第 i 拍 | 1，其余拍为 0 |

2 级流水只增加 PE 内部的延迟，边界注入时序与 v0 相同；每个输出块的最终结果比 v0 晚 1 拍写入 acc。连续算下一个输出块时，第 i 行的下一个 clr = 1 紧跟在本块最后一项之后注入，阵列不需要空拍；上一块的结果会被覆盖，必须在覆盖前读走（见“v1 不支持的功能”中的结果读出）。

## v1 不支持的功能

以下功能 v1 明确不做，写进规格是为了避免以后遗忘；每项都会影响 PE 面积，在阵列架构阶段再定。

| 功能 | v1 的处理 | 以后的可能做法 | 对 PE 的影响 |
| --- | --- | --- | --- |
| 结果读出（drain） | acc 直接引出到端口 | 算完后 acc 逐行往下移位，从阵列底部读出 | 多一个 drain 模式信号和一个 32 位二选一 |
| 暂停（stall） | 假设数据总能及时供上 | 全局时钟使能，数据不到时冻结整个阵列 | 每个寄存器多一个使能 |
| 更快的累加器 | 32 位进位传播加法器，是 v1 的关键路径 | carry-save 累加，读出时再合并 | acc 寄存器位数约翻倍，读出多一次加法 |
| 饱和 | 补码自然回绕 | 累加溢出时钳位到最大或最小值 | 多一组比较和选择逻辑 |
| 时钟门控 | 不做 | en = 0 时关掉 acc 的时钟以省功耗 | 需要插入 ICG 单元，CTS 更复杂 |
| 其他精度 | 只支持 INT8 | 用参数 DW 试 INT4 或 INT16 | 改参数重新综合即可 |

## 代码规范

RTL 必须能直接进 Yosys 综合，不得出现 FPGA 专用写法。

- 文件用 .sv：一个文件一个模块，文件名与模块名相同（`pe.sv`、`pe_wrap.sv`）
- 只用保守子集：`logic`、`always_ff`、`always_comb`、`localparam`、`parameter int`；`typedef enum` 留到控制器状态机再用
- 暂不使用：`interface`、端口上的 `struct`、`package` 里的复杂类型；`assert` 只在仿真中使用，并用 `` `ifndef SYNTHESIS `` 包起来
- 时序逻辑只用 `always_ff @(posedge clk)` 和非阻塞赋值 `<=`；组合逻辑用 `assign` 或 `always_comb` 加阻塞赋值
- 不能有 latch（`always_comb` 的每个分支都要赋值）、`initial` 块、`#` 延时、FPGA 原语（DSP、BRAM）
- 所有有符号信号显式声明 `signed`；不同位宽相加前显式符号扩展
- 端口顺序：时钟复位 → 输入 → 输出，与端口定义表一致
- `verilator --lint-only -Wall` 零 warning
- 读入方式：v0 已确认容器里的 Yosys 0.71 内置 slang，LibreLane 3.1 用 `"USE_SLANG": true` 直接读 .sv

## 验证计划

用 Python 黄金模型逐拍比对 RTL；门级网表再用形式等价检查和门级仿真双重确认。

| 层次 | 工具 | 说明 |
| --- | --- | --- |
| RTL 仿真 | Verilator + cocotb | 速度快，跑 10 万拍随机测试 |
| 门级仿真 | Icarus Verilog + sky130\_fd\_sc\_hd 功能模型（`-DFUNCTIONAL -DUNIT_DELAY=#1`） | Verilator 不支持单元库里的 UDP，且是二值仿真，看不到 X |
| 形式等价 | Yosys `sat -tempinduct` | 证明最终网表从任意初始状态出发、在 acc 首次装载后与 RTL 一致 |

测试台在时钟沿后 2 ns 采样，RTL 和门级都适用（功能模型的触发器有 1 ns clk→Q 延迟）。

**黄金模型**：按“功能行为”一节实现 2 级流水的时序，每拍输出 acc 和四个转发寄存器的期望值；累加按 32 位补码回绕计算，保证 bit-exact。

| 编号 | 用例 | 检查点 |
| --- | --- | --- |
| T1 | 复位 | 复位后 `en_out`、`clr_out` 为 0 |
| T2 | 单次装载 | en = 1、clr = 1 输入后第 2 拍 acc = a × b |
| T3 | 连续累加 | K = 3 时得到点积，如 1·1 + 2·0 + 3·2 = 7 |
| T4 | en 空拍 | en = 0 时 acc 保持，即使 clr = 1 也不变 |
| T5 | 连续输出块 | 上一块最后一项后紧接 clr = 1，新块结果不含旧值 |
| T6 | 边界乘积 | (−128)×(−128) = 16384，(−128)×127 = −16256，127×127 = 16129 |
| T7 | 符号扩展 | 负乘积累加到正 acc 上结果正确，如 100 + (−1)×1 = 99 |
| T8 | 溢出回绕 | 1 次装载 + 131070 次 (−128)×(−128) 到 2³¹ − 16384，再越过上限和下限各回绕一次，结果与黄金模型一致 |
| T9 | 转发寄存器 | `a_out`、`b_out`、`en_out`、`clr_out` 每拍等于上一拍输入，且不受 en 影响 |
| T10 | 随机测试 | 10 万拍随机 a、b、en、clr，逐拍比对，固定随机种子可复现 |

测试台本身要用故意改错的 RTL 检验：乘法当 unsigned、en = 0 时 clr 仍装载、乘积零扩展，每种都必须有用例失败。

**验收标准**

- [x] T1 ～ T10 在 RTL 仿真中全部通过
- [x] Verilator lint 零 warning
- [x] Yosys 综合日志中没有 latch
- [x] 形式等价：综合网表和最终网表都证明与 RTL 一致
- [x] 门级仿真：acc 复位时 T1 ～ T10 全过；acc 不复位时，acc 首次装载之后的用例全过（X 悲观传播造成的失败由形式等价覆盖）
- [x] DRC（Magic、KLayout）、LVS、天线违例都为 0

## 后端测量计划

目标是得到 2 级流水 PE 在 sky130A 下的综合面积和签核频率，用来估算 8×8 阵列。

**签核频率的定义**：nom 和 max 寄生下所有 corner 的 setup、hold 都干净，DRC、LVS 为 0，且 LibreLane 正常退出的最小周期。用 1 / (周期 − WNS) 算出的是外推值，只作参考，而且只能用同一网表的结果。

**测量用 wrapper**（`pe_wrap.sv`）

- 在 `a_in`、`b_in`、`en_in`、`clr_in` 前各加一级寄存器，模拟阵列中前一个 PE 的转发寄存器
- PE 的输出本身已是寄存器，直接接到 wrapper 端口
- 报告面积时只统计 PE 本身，扣除 wrapper 多出的 18 个触发器
- DIE\_AREA 120 × 120 µm，PDN 间距 30 µm（沿用 v0）

**测量步骤**

1. 综合：记录 Yosys `stat` 的单元数和面积，并在 resolved config 中记下实际生效的 `SYNTH_STRATEGY`；乘法器、加法器、寄存器的占比用单独综合子模块的办法得到
2. 时钟扫描：`CLOCK_PERIOD` 从 16 ns 到 9 ns，每 1 ns 一点。v0 实测 15 ns 以上的网表与周期无关，宽松区间不必再跑
3. 两组后端设置都跑：默认流程作为基线；调参流程用 `PL_RESIZER_SETUP_SLACK_MARGIN = 1.0`、`GRT_RESIZER_SETUP_SLACK_MARGIN = 0.5`、打开 `RUN_POST_GRT_RESIZER_TIMING`、`DESIGN_REPAIR_MAX_SLEW_PCT = 40`
4. 读 STA：setup 同时记录 tt、nom\_ss、max\_ss，hold 记录 ff；另记 ss corner 的 max slew 违例数
5. 确定签核频率：按上面的定义取最小的干净周期
6. 关键路径：用逻辑锥分类（`scripts/path_breakdown.py`）把 ss 路径拆成乘法器、加法器与选择两段。不要靠拆子模块来量：v0 实测层次保不住，而且会改变网表
7. 签核：DRC、LVS 干净，导出 GDS

**结果记录（调参流程）**

| CLOCK\_PERIOD（ns） | tt setup WNS（ns） | nom\_ss setup WNS（ns） | max\_ss setup WNS（ns） | ff hold WNS（ns） | DRC / LVS | 签核是否干净 |
| --- | --- | --- | --- | --- | --- | --- |
| 16 | 9.349 | 3.348 | 3.090 | 0.118 | 0（Magic）/ 0（KLayout）/ 0 | 是 |
| 15 | 8.349 | 2.348 | 2.090 | 0.118 | 0（Magic）/ 0（KLayout）/ 0 | 是 |
| 14 | 7.349 | 1.348 | 1.090 | 0.118 | 0（Magic）/ 0（KLayout）/ 0 | 是 |
| 13 | 6.349 | 0.348 | 0.090 | 0.118 | 0（Magic）/ 0（KLayout）/ 0 | 是 |
| 12 | 5.600 | -0.131 | -0.362 | 0.121 | 0（Magic）/ 0（KLayout）/ 0 | 否（nom_ss、max_ss setup 违例，LibreLane 退出码 2） |
| 11 | 5.124 | -0.138 | -0.360 | 0.119 | 0（Magic）/ 0（KLayout）/ 0 | 否（nom_ss、max_ss setup 违例，LibreLane 退出码 2） |
| 10 | 4.795 | 0.146 | -0.008 | 0.125 | 0（Magic）/ 0（KLayout）/ 0 | 否（max_ss setup 违例，LibreLane 退出码 2） |
| 9 | 4.036 | -0.209 | -0.485 | 0.128 | 0（Magic）/ 0（KLayout）/ 0 | 否（nom_ss、max_ss setup 违例，LibreLane 退出码 2） |

默认流程按同一张表另记一份，作为基线。

| 面积与频率项 | 结果 |
| --- | --- |
| PE 综合面积（µm²） | 6624（pe_wrap 综合 6984.2 − wrapper 的 18 个 dfxtp_1 共 360.3）；单独综合 pe 为 6432 |
| 单元数 | 875（pe_wrap 893 − 18）；单独综合 pe 为 883 |
| 乘法器占比 | 46%（单独综合 8×8 有符号乘法器 2972 µm²，以单独综合 pe 的 6432 为分母） |
| 加法器与选择占比 | 40%（32 位加法器 + clr 选择 + en 保持 + acc 复位 2546 µm²）；其中纯加法器 1348，21% |
| 寄存器占比 | 21%（66 个 dfxtp_1，1320 µm²）；三项合计 106%，多出的部分是单独综合与整体综合的差 |
| 实际综合策略（resolved config） | DELAY 4（所有 v1 运行；也是 LibreLane 3.1.0.dev8 的默认值） |
| 签核周期（ns）/ 签核频率（MHz） | 10 / 100（默认流程）；调参流程最小干净周期为 13 / 76.9 |
| 外推 fmax（MHz，参考） | 104.6（nom_ss）/ 102.5（max_ss），默认流程 10 ns 同一网表；只作参考，不是签核结果 |
| 8×8 阵列面积估算（PE 面积 × 64，µm²） | 423,900（约 0.42 mm²，只算单元；按单独综合 pe 为 411,600） |

**对比实验（可选）**：在 2 级流水基础上试 carry-save 累加器，看累加环缩短后签核频率能提到多少、面积代价多大。另可用 LibreLane 的 SynthesisExploration 流程把 9 种综合策略都跑一遍。

## 待定问题与版本记录

下面的问题在写 NPU 阵列规格之前回答。

- [ ] acc 是否复位：用同一种方法（单独综合 pe、同一综合策略）重测不复位、acc 复位、全部复位三个版本的面积。v0 的 +8.1% 和 +3.2% 用的是不同测法，且综合面积有约 ±5% 的噪声。差距在 5% 以内就给 acc 加复位
- [ ] 核对 LibreLane 默认的 `SYNTH_STRATEGY`：老 OpenLane 文档写的默认值是 AREA 0，v0 报告写的是 DELAY 4，以 v0 运行目录的 resolved config 为准
- [ ] 阵列级频率：单 PE 的 100 MHz 在 8×8 阵列中能否保持（线长、b 的扇出、时钟树），以及 sky130 SRAM 宏的访问时间是否成为系统频率上限
- [ ] 结果读出方式：移位 drain 还是其他方案？是否需要双缓冲 acc，让读出和下一块计算重叠？
- [ ] 是否需要 stall？取决于 buffer 与片外带宽能否保证每拍供数

| 版本 | 日期 | 变更 |
| --- | --- | --- |
| v1 | 2026-12-19 | 根据 v0 实测修订：默认 2 级流水；16 位乘积显式符号扩展；门级仿真改用 Icarus，增加形式等价验收；定义签核频率；扫描改为 9～16 ns；综合策略用 DELAY 系列并记录实际值；acc 复位待定 |
| v0 | 2026-12-19 | 初版：INT8 有符号、INT32 累加、1 级流水、en/clr 随 a 往右传、同步复位只复位控制寄存器、RTL 用 SystemVerilog 保守子集 |
