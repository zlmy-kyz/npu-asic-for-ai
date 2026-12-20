# npu-asic-for-ai

一个面向 AI 推理的 NPU，用开源工具链从 RTL 走到 GDSII。

- 工艺：SkyWater sky130A，标准单元库 sky130_fd_sc_hd
- 工具：IIC-OSIC-TOOLS（LibreLane 3.1、Yosys + slang、OpenROAD、Verilator、cocotb、Icarus、Magic、KLayout）
- 架构：INT8 output-stationary 脉动阵列，第一版计划 8×8

## 进度

| 版本 | 内容 | 状态 |
| --- | --- | --- |
| v0 | 单个 PE，1 级流水 | 完成：sky130A 签核 15 ns（66.7 MHz），PE 综合面积 5931 µm² |
| v1 | 单个 PE，2 级流水 | 规格已定，实现中 |

## 目录

- `v0/`：PE v0 的规格、填好数据的规格、结果报告（RESULTS.md）、问题记录（ISSUES.md）
- `v1/`：PE v1 的规格和任务说明（TASK.md）
