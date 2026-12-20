# PE 规格 v0：INT8 output-stationary 处理单元

2026年12月19日 · @zlmyk

## 概述

本规格定义 NPU 脉动阵列中的单个处理单元（PE）：每拍完成一次 INT8 × INT8 有符号乘加，结果累加在 PE 内部的 INT32 寄存器里。v0 的目标是在 sky130A 上用 IIC-OSIC-TOOLS（LibreLane）把它从 RTL 跑到 GDS，测出单个 PE 的面积和 fmax，作为后续 NPU 规格的依据。

- 使用场景：N×N output-stationary 脉动阵列，第一版阵列计划为 8×8
- 工艺：sky130A，标准单元库 sky130\_fd\_sc\_hd
- v0 交付物：通过验证的 RTL、测量用 wrapper、GDS、面积与时序数据表

## 基本参数

| 项目 | 规格 |
| --- | --- |
| 运算 | INT8 × INT8 有符号乘法，INT32 有符号累加 |
| 数据流 | output-stationary：a 往右传，b 往下传，psum 留在 PE 的 acc 里 |
| 流水 | 1 级：上一级转发寄存器 → 乘加 → acc 寄存器；PE 内部不对 a\_in、b\_in 再打拍 |
| 时钟 | 单时钟域，上升沿触发，无时钟门控 |
| 复位 | 同步复位，低有效（`rst_n`），只复位控制寄存器 |
| 乘法器 | 直接写 `*`，由 Yosys 推断 |
| 参数 | `DW = 8`（输入位宽），`AW = 32`（累加位宽） |
| RTL 语言 | SystemVerilog（.sv），只用保守子集，见“代码规范” |
| 每个 PE 的寄存器 | a\_out 8 位、b\_out 8 位、en\_out 1 位、clr\_out 1 位、acc 32 位，共 50 位 |

## 端口定义

所有 `_out` 端口都直接由寄存器驱动，中间不经过组合逻辑。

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
| `en_out` | out | 1 | — | `en_in` 打一拍，送给右边 PE |
| `clr_out` | out | 1 | — | `clr_in` 打一拍，送给右边 PE |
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

每个时钟上升沿，acc 按下表更新；转发寄存器则无条件更新。

**acc 更新规则**

| `en_in` | `clr_in` | 下一拍 acc | 用途 |
| --- | --- | --- | --- |
| 0 | x | acc（保持） | 空拍或本 PE 尚未收到数据；此时 clr 被忽略 |
| 1 | 1 | a\_in × b\_in | 新输出块的第一项：直接装载，丢弃旧 psum |
| 1 | 0 | acc + a\_in × b\_in | 正常累加 |

**转发寄存器**：`a_out`、`b_out`、`en_out`、`clr_out` 每拍都更新为对应输入的值，不受 `en_in` 控制。数据必须一直往前流，en 只决定本 PE 自己加不加。

**时延**

- acc：输入到达后 1 拍更新
- `a_out`、`b_out`、`en_out`、`clr_out`：等于对应输入延迟 1 拍
- 阵列中 PE(i,j) 在第 i + j + k 拍处理第 k 项，N×N 阵列算一个 K 项输出块需要 K + 2(N−1) 拍

参考实现：

```systemverilog
logic signed [2*DW-1:0] prod;
assign prod = a_in * b_in;

always_ff @(posedge clk) begin
  a_out <= a_in;
  b_out <= b_in;
  if (!rst_n) begin
    en_out  <= 1'b0;
    clr_out <= 1'b0;
  end else begin
    en_out  <= en_in;
    clr_out <= clr_in;
  end
  if (en_in) acc <= clr_in ? prod : acc + prod;
end
```

## 数值规格

输入、乘积和累加全部按二进制补码有符号数处理；溢出时自然回绕，不做饱和。

- 输入范围：−128 ～ 127
- 乘积范围：−16256 ～ 16384，16 位有符号；最大绝对值出现在 (−128) × (−128) = 16384 = 2¹⁴
- 累加：乘积符号扩展到 32 位后再相加
- 保证不溢出的累加项数：K < 2¹⁷ = 131072

```latex
K \cdot 2^{14} \le 2^{31} - 1 \;\Rightarrow\; K \le 131071
```

YOLO 类网络单层的 K 一般在几百到几千，远低于这个上限。

**有符号写法要求**：`a_in`、`b_in`、`prod`、`acc` 必须全部声明为 `signed`。Verilog 表达式里只要有一个操作数是 unsigned，整个表达式就会按 unsigned 计算，乘积不会做符号扩展。部分选择（如 `a[7:0]`）和拼接的结果都是 unsigned，需要时用 `$signed()` 转回。

## 复位与初始化

只复位 `en_out` 和 `clr_out`，数据寄存器和 acc 不复位，以节省面积。

| 寄存器 | 复位 | 复位值 | 理由 |
| --- | --- | --- | --- |
| `en_out` | 是 | 0 | 上电后若为 1，右边 PE 会把未知数据累加进去 |
| `clr_out` | 是 | 0 | 同上，避免误装载 |
| `a_out`、`b_out` | 否 | — | en = 0 时不会被使用，有效数据到达后自然覆盖 |
| `acc` | 否 | — | 第一次被使用时由 clr = 1 直接装载，旧值无意义 |

- 复位为同步复位，低有效，与 CPU 保持一致
- 仿真中 `a_out`、`b_out`、`acc` 在第一个有效数据到达前为 X，属于预期行为；testbench 只在 acc 被 clr 装载之后检查它的值
- 若综合后发现不复位的面积收益很小，或门级仿真中 X 传播带来麻烦，可改为全部复位，并在版本记录中注明

## 阵列连接约定

PE 只和上下左右的相邻 PE 相连；只有最左一列和最上一行直接从 buffer 取数。

```verilog
assign a_in[i][j]   = (j == 0) ? a_edge[i]   : a_out[i][j-1];
assign b_in[i][j]   = (i == 0) ? b_edge[j]   : b_out[i-1][j];
assign en_in[i][j]  = (j == 0) ? en_edge[i]  : en_out[i][j-1];
assign clr_in[i][j] = (j == 0) ? clr_edge[i] : clr_out[i][j-1];
```

- 悬空端口：最右一列的 `a_out`、`en_out`、`clr_out` 和最底一行的 `b_out` 不接，由综合工具删除
- en、clr 只沿 a 的方向（往右）传递；b 方向因输入已经斜着进入，同一拍必然对齐，不需要再传一份

**边界注入时序**（一个输出块，共 K 项，从第 0 拍开始）

| 信号 | 注入位置 | 有效拍 | 值 |
| --- | --- | --- | --- |
| `a_edge[i]` | 第 i 行左边界 | 第 i + k 拍 | A\[i\]\[k\]，k = 0 ～ K−1 |
| `b_edge[j]` | 第 j 列上边界 | 第 j + k 拍 | B\[k\]\[j\]，k = 0 ～ K−1 |
| `en_edge[i]` | 第 i 行左边界 | 第 i ～ i + K−1 拍 | 1，其余拍为 0 |
| `clr_edge[i]` | 第 i 行左边界 | 第 i 拍 | 1，其余拍为 0 |

连续算下一个输出块时，第 i 行的下一个 clr = 1 紧跟在本块最后一项之后注入，阵列不需要空拍。注意此时上一块的结果会被覆盖，必须在覆盖前读走（见“v0 不支持的功能”中的结果读出）。

## v0 不支持的功能

以下功能 v0 明确不做，写进规格是为了避免以后遗忘；每项都会影响 PE 面积，在阵列架构阶段再定。

| 功能 | v0 的处理 | 以后的可能做法 | 对 PE 的影响 |
| --- | --- | --- | --- |
| 结果读出（drain） | acc 直接引出到端口 | 算完后 acc 逐行往下移位，从阵列底部读出 | 多一个 drain 模式信号和一个 32 位二选一 |
| 暂停（stall） | 假设数据总能及时供上 | 全局时钟使能，数据不到时冻结整个阵列 | 每个寄存器多一个使能 |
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
- 所有有符号信号显式声明 `signed`
- 端口顺序：时钟复位 → 输入 → 输出，与端口定义表一致
- `verilator --lint-only -Wall` 零 warning；仿真用 Verilator，不用 Icarus Verilog
- 写 PE 之前，先用一个最小的 .sv 文件跑通 LibreLane 综合，并在容器里运行 `yosys -p "help read_slang"` 确认是否带 slang；走不通就退回 .v

## 验证计划

用 Python 黄金模型逐拍比对 RTL，所有用例在 RTL 仿真和门级仿真中都要通过。工具为 Verilator + cocotb（容器内已带）。

**黄金模型**：按“功能行为”一节的真值表实现，每拍输出 acc 和四个转发寄存器的期望值；累加按 32 位补码回绕计算（取低 32 位后转有符号），保证 bit-exact。

| 编号 | 用例 | 检查点 |
| --- | --- | --- |
| T1 | 复位 | 复位后 `en_out`、`clr_out` 为 0 |
| T2 | 单次装载 | en = 1、clr = 1 后 acc = a × b |
| T3 | 连续累加 | K = 3 时得到点积，如 1·1 + 2·0 + 3·2 = 7 |
| T4 | en 空拍 | en = 0 时 acc 保持，即使 clr = 1 也不变 |
| T5 | 连续输出块 | 上一块最后一项后紧接 clr = 1，新块结果不含旧值 |
| T6 | 边界乘积 | (−128)×(−128) = 16384，(−128)×127 = −16256，127×127 = 16129 |
| T7 | 符号扩展 | 负乘积累加到正 acc 上结果正确，如 100 + (−1)×1 = 99 |
| T8 | 溢出回绕 | acc 接近 2³¹ − 1 时再加正乘积，结果与黄金模型一致 |
| T9 | 转发寄存器 | `a_out`、`b_out`、`en_out`、`clr_out` 每拍等于上一拍输入，且不受 en 影响 |
| T10 | 随机测试 | 10 万拍随机 a、b、en、clr，逐拍比对，固定随机种子可复现 |

**验收标准**

- [x] T1 ～ T10 在 RTL 仿真中全部通过
- [x] Verilator lint 零 warning（需把参考实现的 `prod` 声明为 AW 位）
- [x] Yosys 综合日志中没有 latch
- [ ] 用 LibreLane 输出的网表跑门级仿真，T1 ～ T10 全部通过：9/10，T2 失败。原因是 acc 不复位、上电为 X，门级 X 悲观传播；已用 Yosys 形式验证证明网表从任意初始状态都与 RTL 一致。acc 加同步复位后门级 10/10，代价面积 +8.1%。门级仿真用的是 Icarus + sky130 功能模型，Verilator 不支持单元模型里的 UDP

## 后端测量计划

目标是得到单个 PE 在 sky130A 下的综合面积和 ss corner 下的 fmax，用来估算 8×8 阵列。

**测量用 wrapper**（`pe_wrap.sv`）

- 在 `a_in`、`b_in`、`en_in`、`clr_in` 前各加一级寄存器，模拟阵列中前一个 PE 的转发寄存器
- PE 的输出本身已是寄存器，直接接到 wrapper 端口
- 这样关键路径是 wrapper 输入寄存器 → 乘法器 → 加法器 → acc，与阵列中的真实路径一致，不受 IO 约束影响
- 报告面积时只统计 PE 本身，扣除 wrapper 多出的 18 个触发器

**测量步骤**

1. 综合：记录 Yosys `stat` 的单元数和面积；乘法器、加法器、寄存器的占比，可以把它们拆成子模块单独综合来得到
2. 时钟扫描：`CLOCK_PERIOD` 依次取 10、15、20、25、30 ns，每次跑完整 LibreLane 流程
3. 读 STA：记录 tt、ss、ff 三个 corner 的 setup WNS 和 hold WNS
4. 确定 fmax：ss corner setup WNS 刚好为正的最小周期，精确值可用 fmax ≈ 1 / (周期 − WNS) 估算
5. 关键路径：从 ss corner 的时序报告中记下起点、终点，以及乘法器、加法器各自占多少延迟
6. 签核：DRC、LVS 干净，导出 GDS

**结果记录**

| CLOCK\_PERIOD（ns） | tt setup WNS（ns） | ss setup WNS（ns） | ff hold WNS（ns） | DRC / LVS | 备注 |
| --- | --- | --- | --- | --- | --- |
| 30 | 22.387 | 15.620（15.390） | 0.147 | 0 / 0 | 网表与 15～25 ns 完全相同 |
| 25 | 17.451 | 10.620（10.390） | 0.147 | 0 / 0 | 同上 |
| 20 | 12.451 | 5.620（5.390） | 0.147 | 0 / 0 | 同上 |
| 15 | 7.451 | 0.620（0.390） | 0.147 | 0 / 0 | 默认流程能签核的最小周期，主交付 GDS |
| 10 | 3.660 | −1.938（−2.196） | 0.120 | 0 / 0 | ss setup 违例 |

注：ss 为 nom\_ss\_100C\_1v60，括号里是 max\_ss；hold 列为 nom\_ff\_n40C\_1v95。均为 LibreLane 默认流程、`SYNTH_STRATEGY = DELAY 4`。另外补跑了 11～14 ns 和一组调过 resizer 参数的流程（13 ns 时 nom\_ss WNS +0.094 ns），见 RESULTS.md。ss corner 有约 64 个引脚 max slew 略超 0.75 ns，不是 setup/hold 违例。

| 面积项 | 结果 |
| --- | --- |
| PE 综合面积（µm²） | 5931（pe\_wrap 6291.0 扣除 18 个 dfxtp\_1 共 360.3） |
| 单元数 | 约 702 |
| 乘法器占比 | 47%（2972 µm²，Booth 编码） |
| 加法器占比 | 22%（1409 µm²）；连 clr 选择一起 29% |
| 寄存器占比 | 21%（1321 µm²） |
| ss corner fmax（MHz） | 69.5（默认流程）；77.5（调后端参数） |
| 8×8 阵列面积估算（PE 面积 × 64，µm²） | 379,600（约 0.38 mm²，只算单元；利用率 70% 时约 0.54 mm²） |

注：占比来自把乘法器、加法器单独综合，三项合计为单独综合 pe 的 97%。换成 `AREA 0` 综合策略，PE 为 4144 µm²（−30%），但 ss fmax 降到约 48 MHz。

**关键路径（ss，默认流程）**：起点 wrapper 的 b\_q\[3\] 寄存器，终点 acc 的一位。数据路径中乘法器 7.83 ns（14 级），加法器加 clr/en 选择 5.01 ns（10 级），乘法器约占 60%。

**2 级流水对比结果**：PE 综合面积 5962 µm²（+0.5%），调参后 10 ns 全 corner 签核干净，ss fmax 100 MHz；关键路径变为 acc → 32 位加法器 → acc 的累加环。

**对比实验（可选）**：再做一版 2 级流水，乘法后多打一拍，按同样步骤测量，比较面积增加和 fmax 提升。注意 2 级版本中 en、clr 也要多延迟一拍，才能和乘积对齐。

## 待定问题与版本记录

下面的问题等第 0 步测量数据出来后，在写 NPU 阵列规格时回答。

- [ ] 结果读出方式：移位 drain 还是其他方案？是否需要双缓冲 acc，让读出和下一块计算重叠？（v0 没有测量这一项，仍待定）
- [ ] 1 级还是 2 级流水？由 ss corner fmax 与 NPU 频率目标决定。数据：1 级约 69.5～77.5 MHz，2 级 100 MHz，面积只多 0.5%。建议：目标高于 70 MHz 就用 2 级
- [ ] 数据寄存器和 acc 不复位是否值得？由综合面积对比和门级仿真体验决定。数据：acc 复位 +8.1%（DELAY 4），AREA 0 策略下几乎为 0；全部复位 +3.2%（单独综合）；不复位会让门级 T2 失败。需要二选一：acc 加复位，或把门级验收改为“形式等价 + acc 首次装载后的用例通过”
- [ ] 是否需要 stall？取决于 buffer 与片外带宽能否保证每拍供数（v0 没有测量这一项，仍待定）

| 版本 | 日期 | 变更 |
| --- | --- | --- |
| v0 | 2026-12-19 | 初版：INT8 有符号、INT32 累加、1 级流水、en/clr 随 a 往右传、同步复位只复位控制寄存器、RTL 用 SystemVerilog 保守子集 |
| v0（结果） | 2026-12-19 | 填入后端测量结果和验收情况；规格正文未改。待改项：参考实现 `prod` 改为 AW 位；门级仿真改用 Icarus；门级验收与 acc 不复位二选一；ss fmax 注明 nom/max 寄生和是否调参；8×8 估算注明综合策略 |
