# PE v1 任务说明

按 `v1/PE规格v1.md` 完成 PE v1 的 RTL→GDS 全流程。规格正文不要改，需要改的地方写进结果报告。

仓库：https://github.com/zlmykyz-alt/npu-asic-for-ai ，以下路径都相对于仓库根目录。

## 输入

- `v1/PE规格v1.md`：本轮要实现的规格
- `v0/`：v0 的规格、RESULTS.md、ISSUES.md
- v0 的代码：rtl/、tb/、flow/、scripts/、formal/ 目前还只在你云端的 `/mnt/project-files/npu-pe-v0/`，见下面第 0 步。能复用的就复用。如果这个目录已经不在，先停下来说明，不要从头重写 v0
- 环境：与 v0 相同，用 IIC-OSIC-TOOLS（hpretl/iic-osic-tools）、LibreLane 3.1、sky130A。把仓库克隆到本地目录（不要放在 `/mnt/project-files` 下），这样可以直接挂进 Docker 容器，避开 v0 ISSUES 第 1 条的问题

## 第 0 步：把 v0 代码补进仓库

把 `/mnt/project-files/npu-pe-v0/` 里的 rtl/、tb/、flow/、scripts/、formal/，以及 gds/ 里 v0 主交付（p15）的 GDS、网表和 SDC 复制进仓库的 `v0/`。单个文件超过 100 MB 的不要放（GitHub 会拒收），也不要放 LibreLane 的 runs/ 目录。提交后推到 `main`。

## 步骤（按顺序做）

1. **核对综合策略**：打开 v0 运行目录里的 resolved config，确认主表实际用的 `SYNTH_STRATEGY` 是什么，写进报告。
2. **重测复位代价**：三个版本都单独综合 pe、用同一个综合策略，比较面积：不复位、acc 复位、全部复位。
   - acc 复位比不复位多出的面积在 5% 以内：给 acc 加复位
   - 超过 5%：acc 不复位，门级验收改用"形式等价 + acc 首次装载之后的用例通过"
3. **写 v1 RTL**：2 级流水；`prod_q` 存 16 位，进加法器前显式符号扩展；第 2 级直接用 `en_out` / `clr_out` 做控制。黄金模型改成 2 级时序，T1～T10 全部通过；再用故意改错的 RTL 确认测试台能抓到错误。
4. **网表验证**：用形式等价证明综合网表和最终网表都与 RTL 一致；门级仿真用 Icarus + sky130 功能模型。
5. **时钟扫描**：`CLOCK_PERIOD` 从 16 ns 扫到 9 ns，每 1 ns 一点，默认流程和调参流程都跑，把规格里的两张表填完。签核频率严格按规格里的定义来定；外推出来的 fmax 只能当参考，报告里要和签核频率分开写。
6. **SRAM 宏时序**：去看 sky130 SRAM 宏的 lib 文件，记下各个尺寸的面积、访问时间（clk→dout）以及带了哪些 corner。
7. **（可选）**：carry-save 累加器；用 SynthesisExploration 把 9 种综合策略各跑一遍。

## 交付物

新建分支 `v1`，交付物放在仓库的 `v1/` 目录，推到 `v1` 分支，不要直接改 `main`。如果推不上去，就把交付物放到 `/mnt/project-files/npu-pe-v1/`，并说明原因。

`v1/` 下应包括：

- `RESULTS_v1.md`：结论放最前面，数据表格式与 v0 的 RESULTS.md 一致
- `ISSUES_v1.md`：格式与 v0 的 ISSUES.md 一致
- `PE规格v1_已填写.md`：只填空白表格和验收勾选，正文不动
- `rtl/`、`tb/`、`flow/`、`scripts/`、`formal/`、`gds/`、`reports/`：reports 只放 metrics.json 和 STA 汇总，不放 LibreLane 的 runs/ 目录；单个文件不超过 100 MB

## 规则

- 遇到问题就记进 ISSUES；规格没写清楚的地方自己做决定，并写明理由
- 签核频率和外推 fmax 必须分开写，任何时候都不能把外推值当成签核结果
- 比较面积时，两个版本必须用同一种测法和同一个综合策略
