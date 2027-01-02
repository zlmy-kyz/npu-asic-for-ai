# npu-asic-for-ai

一个面向 AI 推理的 INT8 NPU，用开源工具链从 RTL 走到 GDSII。

- 整个 NPU 能自己跑完官方 INT8 版 ResNet-8，已经接进三发射 RISC-V SoC，在 PYNQ-Z2 上 100 MHz 约 2 ms 一张图
- 8×8 阵列在 sky130A 和 IHP SG13G2 上都以 100 MHz 签核；整个 NPU 还在布局布线，没有签核，没有流片
- 第一次看这个项目，从 [项目说明](docs/NPU项目说明.md) 开始；现在做到哪、轮到谁，看 [进度.md](进度.md)

## 基本信息

- 工艺：IHP SG13G2（130 nm），2026-12-29 起。PE v0、v1 和阵列 v0 用的是 SkyWater sky130A，标准单元库 sky130_fd_sc_hd
- 工具：IIC-OSIC-TOOLS（LibreLane 3.1、Yosys + slang、OpenROAD、Verilator、cocotb、Icarus、Magic、KLayout）；FPGA 用 Vivado 2019.2
- 架构：INT8 output-stationary 脉动阵列，8×8；外面是控制器、后处理、DMA 和 48 KB 缓存，对外一个 APB3 寄存器口、一个 64 位突发内存口
- SoC：[advanced-projects](https://github.com/zlmy-kyz/advanced-projects) 的三发射 RISC-V，CPU 核没有改

## 进度

| 版本 | 内容 | 状态 |
| --- | --- | --- |
| v0 | 单个 PE，1 级流水 | 完成：sky130A 签核 15 ns（66.7 MHz），PE 综合面积 5931 µm² |
| v1 | 单个 PE，2 级流水，acc 复位 | 完成：按含 max slew / max cap 的签核定义，AREA 3 综合 + 调参流程 9 ns 签核（111.1 MHz），PE 综合面积 5036 µm² |
| 阵列 v0 | 8×8 PE 阵列 | 10 ns 签核通过（100 MHz），布局后单元面积 0.646 mm²；门级仿真通过，8×8 的综合网表和最终网表都证明和 RTL 等价；独立验收通过 |
| 阵列 v1 | 8×8 PE 阵列移到 IHP SG13G2，单元库 EZ130，RTL 不变 | 10 ns 签核通过（100 MHz），布局后单元面积 0.721 mm²；门级仿真通过，两份网表都证明和 RTL 等价；独立验收还没做完 |
| 缓存 v0 | 48 KB 片上缓存：激活 32 KB，权重 16 KB 边算边搬 | RTL 和仿真完成；后端和 NPU v0 一起做 |
| NPU v0 | 整个 NPU：阵列和缓存加上控制器、后处理、DMA、寄存器 | RTL 和仿真完成，板上 100 MHz、200 张测试图和参考逐个相同；综合面积 2.765 mm²（SRAM 1.584），综合网表证明和 RTL 等价；布局布线停在详细布线之前，还没签核 |
| SoC 集成 v0 | NPU 接进三发射 RISC-V SoC，只做 FPGA | 完成：PYNQ-Z2 上 100 MHz，NPU 在后台跑时 CoreMark 慢 9.5%；独立验收通过 |
| SoC 多时钟 v1 | CPU 和 NPU 各用各的时钟，只做 FPGA | 做完，等独立验收：PYNQ-Z2 上 CPU 155 MHz、NPU 100 MHz，CoreMark 1,144.5 分，NPU 在后台跑时慢 6.1% |

测试图都不是真照片，所以还没有准确率的数据。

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
- `array_v0/`：8×8 PE 阵列 v0 的规格、任务说明（TASK.md）、填好数据的规格、结果报告（RESULTS_array_v0.md）、问题记录（ISSUES_array_v0.md）、独立验收报告（验收报告_v0.md）
  - `rtl/`、`rtl_var/`、`tb/`：RTL、acc 不复位的变体、testbench 和仿真日志
  - `flow/`、`scripts/`、`formal/`、`reports/`：LibreLane 配置和日志、分析脚本、形式等价、每次运行的签核数据
  - `gds/r4_c10/`：交付的 GDS、网表和 SDC（10 ns）
- `array_v1/`：8×8 PE 阵列移到 IHP SG13G2 的规格、任务说明（TASK.md）、填好数据的规格、结果报告（RESULTS_array_v1.md）、问题记录（ISSUES_array_v1.md）；RTL 和测试台用 `array_v0/` 的
  - `flow/`、`scripts/`、`formal/`、`reports/`：流程配置和日志、签核和分析脚本、形式等价、每次运行的签核数据
  - `gds/n8_r3/`：交付的 GDS、网表、DEF、SDC 和寄生参数（10 ns）；`gds/n2/` 是建流程用的 2×2
  - `review/fill_rc/`：把填充金属的寄生加进时序重算的脚本和结果
- `buffer_v0/`：48 KB 缓存的规格、问题记录
  - `rtl/`、`tb/`：RTL、测试台和仿真日志
  - `calc/`：选网络、算容量、数拍数的模型和结果
  - `fpga/`：单独在 FPGA 上检查的文件
- `npu_v0/`：整个 NPU 的规格、整块的签核定义、任务说明（TASK.md）、问题记录（ISSUES_npu_v0.md）
  - `rtl/`、`rtl_var/`、`tb/`：RTL、上板用的变体、测试台和仿真日志；阵列和缓存的 RTL 用 `array_v0/`、`buffer_v0/` 的
  - `model/`、`tools/`、`calc/`：官方 ResNet-8 模型和来源、转换工具、逐拍模型和 TFLite 参考算法
  - `board/`、`fpga/`：PYNQ-Z2 的驱动、自检和上板步骤，Vivado 脚本
  - `flow/`、`scripts/`、`formal/`、`reports/`：流程配置、分析脚本、形式等价、综合到布线前的报告
- `soc_v0/`：把 NPU 接进 RISC-V SoC 的规格、问题记录（ISSUES_soc_v0.md）、独立验收报告（验收报告_v0.md）。只放新写的和改过的文件，用 `setup.sh` 拼出完整的 SoC
- `soc_v1/`：SoC 改成两个时钟的规格和问题记录（ISSUES_soc_v1.md），跨时钟模块也放这里
  - `rtl/`、`npu.patch`：转接和仲裁模块、新的顶层，对原来 SoC 的改动
  - `sw/`、`tools/`：C 驱动、测试和演示程序，电脑这边的上板工具
  - `tb/`、`sim/`、`logs/`：测试、仿真用的检查模块、仿真和上板的日志
  - `fpga/`：Vivado 布线和下载的脚本

LibreLane 的 runs/ 运行目录体积太大，没有放进仓库。
