# 阵列 v0 任务说明

按 `array_v0/阵列规格v0.md`（v0.8）完成 8×8 PE 阵列的 RTL→GDS 全流程。规格正文不要改，需要改的地方写进结果报告。

仓库：https://github.com/zlmy-kyz/npu-asic-for-ai ，以下路径都相对于仓库根目录。

## 输入

- `array_v0/阵列规格v0.md`：本轮规格
- `v1/`：PE v1 的规格、RESULTS_v1.md、ISSUES_v1.md，以及代码（rtl、tb、flow、scripts、formal）
- 环境：
  - 电脑端：WSL Ubuntu，Verilator 5.054、cocotb 2.1.0，版本与云端一致
  - 云端：与 PE v1 相同（IIC-OSIC-TOOLS、LibreLane 3.1、sky130A）。仓库克隆到本地目录，不要放在 `/mnt/project-files` 下

## 分工

| 谁 | 步骤 | 只由这一方改的目录 |
| --- | --- | --- |
| 电脑端 | 第 1～3 步：RTL、RTL 仿真、lint；规格和本文件 | `rtl/`、`rtl_var/`、`tb/` |
| 云端（duet） | 第 4～8 步：综合、布局布线、签核、形式等价、门级仿真 | `flow/`、`scripts/`、`formal/`、`gds/`、`reports/` |

- **交接条件**：A1～A10 全过，改错的 RTL 都被抓到，lint 零 warning。满足后电脑端推到 `array_v0` 分支，云端按那个 commit 跑，并在报告里写明 commit 号
- **退回条件**：只有需要改 RTL 或 testbench 时才退回电脑端，例如 `drain` 广播时序不过；其他问题云端自己处理，写进报告
- 每次推之前先 pull；对方的目录只读

## 第 0 步：收尾 PE v1（已完成，不用再做）

1. `5b55b76`：在 `v1/RESULTS_v1.md` 末尾加一节"按新签核定义复核"：算上 max slew 和 max cap 后，签核结论改为 AREA 3 + 调参流程 9 ns（111.1 MHz）；d10 因 ss corner 的 slew 违例不算签核通过。原有内容不要改
2. `717bc1f`、`c3c380c`：改 summarize 脚本，按 corner（min / nom / max 寄生 × tt / ss / ff）输出 max slew 和 max cap 违例数，签核判断把这两项和天线违例都算进去
3. `64e4f14`：把 v0、v1 的代码、配置和报告推进仓库对应目录。单个文件超过 100 MB 的不要放，也不要放 LibreLane 的 runs/ 目录

## 步骤（按顺序做）

1. **RTL**（电脑端）：阵列版 PE `pe_os`（以 v1 的 acc 复位版为基础）、斜向输入逻辑、读出控制、顶层 `pe_array`，都用参数 N 生成。加两个仿真断言：相邻两个 in_last 至少相隔 3N − 2 拍；`last_q` 和 `drain` 不同时为 1。另交一份 acc 不复位的版本 `rtl_var/noreset/`，供第 8 步对照。
2. **验证**（电脑端）：黄金模型分结果层（numpy 矩阵乘法）和时序层（out_valid、out_row 逐拍核对）。用例 A1～A10 在 N = 8 下全过，A1 用 N = 3。规格时序表里的拍数是手算推导的，以黄金模型和 RTL 逐拍对上为准；对不上时先查清楚原因，再在报告里写明哪边错了。故意改错的 RTL 每种都要被抓到。
3. **lint**（电脑端）：`verilator --lint-only -Wall` 零 warning。做完第 1～3 步就交接。
4. **综合策略筛选**（云端，以下都是）：先只跑综合，检查有没有 latch、面积和布局前时序，没问题再往下跑。综合方式按规格 v0.2 用分模块综合。对 `pe_array` 跑 SynthesisExploration。签核点用 AREA 3，DELAY 4 在 10 ns 跑一次作对照。芯片尺寸按规格；布局后利用率超过 75% 就放大一档重跑。
5. **时钟扫描**：按规格 v0.8 的“运行计划”分轮跑，签核频率已定为 100 MHz（`r4_c10`），不再找频率上限，每轮跑完就推上来。签核严格按规格的定义（含 max slew、max cap、天线违例）；max fanout 和超过 0.2 pF 的 cap 只记录，不计入签核。
   - v0.7 开跑前的三项检查和 10 ns 签核已完成（`fa182df`，ISSUES 第 42～45 条），不用再做
   - 以后每次运行都把 `flow/logs/<run>.tail.txt` 和详细布线里每一轮天线修复的条数放进仓库，报告里引用的数要能在仓库里找到出处
6. **网表验证**：形式等价先试整个阵列，证不出来就按规格写的退路处理；门级仿真用签核点的最终网表。签核点就是 `r4_c10`，不等第 5 步剩下的运行。
   - 形式等价要证明综合网表、最终网表都和 RTL（`7a300d0`）等价，并用一个改错的 RTL 或网表证明它抓得到错
   - 门级仿真的入口在 `tb/Makefile`（`GLS=1`），`r4_c10` 的最终网表跑 A3、A4、A7 和 A10 的前 100 个块。A1 是 N = 3 的用例，用同样的综合设置另做一份 N = 3 的综合网表来跑，并在报告里写明
   - A7 里有一个 K = 131073 的块，Icarus 可能很慢。先量每秒能跑多少拍，预计超过 12 小时就先报告
7. **测量**：填完规格"结果记录"那张表。关键路径按 PE 乘法级、PE 累加级、drain 广播、斜向寄存器、接口分类；记录时钟树延迟和 skew；每次运行的耗时也要记下。
8. **acc 复位对照**：就是第 5 步第 3 轮里的那一次，10 ns、955 µm，和 `r4_c10` 比。把 acc 不复位的阵列（`rtl_var/noreset/`）再跑一次全流程，比较面积和签核结果。

如果单次全流程超过 3 小时，先停下来在报告里说明，并提出怎么缩减扫描点，不要自行大幅删减。

## 交付物

新建分支 `array_v0`，放在仓库的 `array_v0/` 目录下，推到这个分支，不要直接改 `main`。推不上去就放到 `/mnt/project-files/npu-array-v0/`，并说明原因。

- `RESULTS_array_v0.md`：结论放最前面；签核频率和外推 fmax 分开写
- `ISSUES_array_v0.md`：格式与之前的 ISSUES 一致，分“RTL 与验证”和“后端”两节；电脑端交接时写第一节，云端接着写第二节
- `阵列规格v0_已填写.md`：只填空白表格和验收勾选，正文不动
- `rtl/`、`rtl_var/`、`tb/`、`flow/`、`scripts/`、`formal/`、`gds/`、`reports/`
  - `tb/logs/`：RTL 仿真和改错 RTL 的日志
  - `reports/gls/`：门级仿真的日志
  - `reports/<run>/`：只放 metrics.json、resolved.json、synth_stat.rpt 和 STA 汇总。没有 synth_stat.rpt，汇总表里就没有综合面积
  - `flow/logs/<run>.exit`：LibreLane 退出码。签核脚本找不到这个文件会直接判不通过

## 规则

- 遇到问题就记进 ISSUES；规格没写清楚的地方自己做决定，并写明理由
- 签核频率和外推 fmax 必须分开写，外推值永远不能当成签核结果
- 比较面积时，两个版本必须用同一种测法、同一个综合策略
