# npu-asic-for-ai

一个面向 AI 推理的 NPU，用开源工具链从 RTL 走到 GDSII。

- 工艺：IHP SG13G2（130 nm），2026-12-29 起。PE v0、v1 和阵列 v0 用的是 SkyWater sky130A，标准单元库 sky130_fd_sc_hd
- 工具：IIC-OSIC-TOOLS（LibreLane 3.1、Yosys + slang、OpenROAD、Verilator、cocotb、Icarus、Magic、KLayout）
- 架构：INT8 output-stationary 脉动阵列，第一版计划 8×8

## 进度

| 版本 | 内容 | 状态 |
| --- | --- | --- |
| v0 | 单个 PE，1 级流水 | 完成：sky130A 签核 15 ns（66.7 MHz），PE 综合面积 5931 µm² |
| v1 | 单个 PE，2 级流水，acc 复位 | 完成：按含 max slew / max cap 的签核定义，AREA 3 综合 + 调参流程 9 ns 签核（111.1 MHz），PE 综合面积 5036 µm² |
| 阵列 v0 | 8×8 PE 阵列 | 10 ns 签核通过（100 MHz），布局后单元面积 0.646 mm²；门级仿真通过，8×8 的综合网表和最终网表都证明和 RTL 等价；独立验收通过 |
| 阵列 v1 | 8×8 PE 阵列移到 IHP SG13G2，单元库 EZ130，RTL 不变 | 第 0 步（N = 2，建流程和签核检查）、第 1 步（8×8 综合筛选）做完，8×8 的布局布线还没开始 |

## 目录

- `docs/`：项目说明，给第一次看这个项目的人：结果、架构、验证、后端、碰到的难题。`NPU项目说明.md` 和 `NPU项目说明.html` 内容相同，写于 2027-01-01
- `v0/`：PE v0 的规格、填好数据的规格、结果报告（RESULTS.md）、问题记录（ISSUES.md）
  - `rtl/`：PE 和外包一层寄存器的 pe_wrap 的 RTL
  - `rtl_var/`：做对比用的 RTL 变体（复位方式、2 级流水、拆分）
  - `tb/`：cocotb testbench、golden 模型和仿真日志
  - `formal/`：Yosys 等价性检查脚本和日志
  - `scripts/`：时序路径分析脚本
  - `flow/`：每次 LibreLane 运行的 config、扫描脚本和汇总表 sweep_summary.csv
  - `pe_wrap.bin`：签核版本（15 ns）的 GDS
- `v1/`：PE v1 的规格、任务说明（TASK.md）、填好数据的规格、结果报告（RESULTS_v1.md）、问题记录（ISSUES_v1.md）
  - `rtl/`：PE 和 pe_wrap 的 RTL
  - `rtl_var/`：RTL 变体（acc 复位、全复位、无复位、CSA 累加）
  - `tb/`：cocotb testbench、golden 模型、变异测试（mutants）和仿真日志
  - `formal/`：Yosys 等价性检查脚本和日志
  - `scripts/`：时序路径分析、面积统计、打包等脚本
  - `flow/`：每次 LibreLane 运行的 config、扫描脚本、汇总表 sweep_summary.csv、日志，以及按复位方式做的综合面积对比（synth_rst/）
  - `reports/`：每次运行的各 corner setup/hold STA 报告、metrics 和综合统计，目录名和 sweep_summary.csv 的 run 列对应
  - `gds/`：几次签核运行的 GDS、网表、SDC 和 STA 汇总
  - `pe_wrap.bin`：d10 运行（DELAY 4，10 ns）的 GDS
- `array_v1/`：8×8 PE 阵列移到 IHP SG13G2 的规格、任务说明（TASK.md）、问题记录；RTL 和测试台用 `array_v0/` 的
- `array_v0/`：8×8 PE 阵列 v0 的规格、任务说明（TASK.md）、填好数据的规格、结果报告（RESULTS_array_v0.md）、问题记录（ISSUES_array_v0.md）、独立验收报告（验收报告_v0.md）
  - `rtl/`、`rtl_var/`、`tb/`：RTL、acc 不复位的变体、testbench 和仿真日志
  - `flow/`、`scripts/`、`formal/`、`reports/`：LibreLane 配置和日志、分析脚本、形式等价、每次运行的签核数据
  - `gds/r4_c10/`：交付的 GDS、网表和 SDC（10 ns）

LibreLane 的 runs/ 运行目录体积太大，没有放进仓库。
