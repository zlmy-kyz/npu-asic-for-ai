# 阵列 v0 结果（云端）

RTL：`array_v0` 分支 commit `7a300d0`（电脑端交接版，rtl/ 和 tb/ 未改）。工具：IIC-OSIC-TOOLS（hpretl/iic-osic-tools:latest，2026-12-20 拉取），LibreLane 3.1.0.dev8，sky130A / sky130_fd_sc_hd。

## 结论（第 4 步：只跑了综合，还没有布局布线）

- **没有 latch**：两组共 20 次综合，latch.rpt 都为空，网表里没有 `dl*` 单元。
- **FF 数和电脑端的预测完全一致**：按规格写的“一起综合”（整体展平后综合，LibreLane 默认）是 **6661**，等价的对角线控制 FF 被合并（控制 FF 356 → 61）；先按模块综合再展平是 **6956**，没有合并。
- **整体展平综合时，PE 的乘法级和累加级在布局前就几乎没有余量**：10 ns、ss、插缓冲后，AREA 3 只有 +0.089 ns，DELAY 4 +0.055 ns，其余 8 种为负。按 PE v1 的经验，布局后还会再掉约 1.6 ns，10 ns 很可能签不下来。
- **先按模块综合再展平（`SYNTH_HIERARCHY_MODE: deferred_flatten`）余量多约 2.7 ns**：AREA 3 +2.84 ns、DELAY 4 +2.08 ns，和 PE v1 布局前的 +2.09 ns 同一水平；代价是综合面积多 7%（AREA 3：429,837 对 401,317 µm²）。布局布线仍是扁平的，不做硬宏。
- **建议全流程用分模块综合，3 种策略是 AREA 3、DELAY 4、DELAY 1**，芯片分别 865、955、875 µm 见方（60% 利用率）。这一点改变了综合方式，等用户确认后再跑第 5 步。

布局前的数都是估算：理想时钟、没有连线。只用来筛选策略，不是签核结果，也不能外推频率。

## 1. 两组 SynthesisExploration

规格的签核目标是 10 ns，两组都在 `CLOCK_PERIOD = 10` 下跑。SDC 用 LibreLane 默认（输入、输出延迟各 20%，时钟不确定度 0.25 ns）。

- “整体展平”：`flow/config_explore.json`，LibreLane 默认 `SYNTH_HIERARCHY_MODE: flatten`，运行 `explore`
- “分模块综合”：`flow/config_explore_dfl.json`，`SYNTH_HIERARCHY_MODE: deferred_flatten` 加 `SLANG_ARGUMENTS: --keep-hierarchy`，运行 `explore_dfl`。每个模块单独综合、映射，最后展平成一个网表，后端照样是扁平的

两次退出码都是 0（`flow/logs/explore.exit`、`explore_dfl.exit`），每种策略综合 10～50 秒。

**为什么不直接用 LibreLane 表里的 WNS**：布局前网表里的大扇出网络还没有插缓冲。比如整体展平后，一条对角线合并后的 `last_q` 经一个 nand2_1 直接驱动 256 个影子寄存器的使能端，ss 下 slew 12 ns，LibreLane 报 −6.1 ns；DELAY 0～3 和 AREA 0～2 也被这类网络拖到 −20 ～ −40 ns。这些在布局后 repair_design 都会修掉。所以另写了 `scripts/prelayout_sta.py`：对同一网表做一次不放置的 `buffer_ports` + `repair_design`（连线长度为 0，只插缓冲），再按终点分类报寄存器到寄存器的最差余量。下表的“乘法级”“累加级”就是这样得到的，nom_ss_100C_1v60。

**整体展平（规格原文的做法）**

| SYNTH_STRATEGY | 综合面积（µm²） | 单元数 | FF | latch | LibreLane ss WNS（ns） | 乘法级 ss（ns） | 累加级 ss（ns） |
| --- | --- | --- | --- | --- | --- | --- | --- |
| DEFAULT | 388,768 | 42,254 | 6661 | 0 | −14.701 | −1.553 | −14.701 |
| AREA 0 | 367,532 | 38,443 | 6661 | 0 | −39.297 | −1.116 | −18.833 |
| AREA 1 | 368,082 | 37,668 | 6661 | 0 | −39.482 | −0.331 | −18.841 |
| AREA 2 | 366,994 | 37,003 | 6661 | 0 | −41.081 | −2.828 | −18.841 |
| **AREA 3** | 401,317 | 53,590 | 6661 | 0 | −6.108 | **0.089** | **0.311** |
| DELAY 0 | 400,149 | 40,919 | 6661 | 0 | −36.247 | −1.974 | −1.664 |
| DELAY 1 | 396,557 | 42,048 | 6661 | 0 | −36.232 | −1.414 | −0.706 |
| DELAY 2 | 396,360 | 41,629 | 6661 | 0 | −36.193 | −1.777 | −0.905 |
| DELAY 3 | 402,367 | 41,706 | 6661 | 0 | −36.264 | −0.954 | −0.859 |
| **DELAY 4** | 487,654 | 61,309 | 6661 | 0 | −7.671 | **0.055** | **0.076** |

DEFAULT 和 AREA 0～2 的累加器被映射成行波进位（一串 maj3），ss 下要 24 ns，插缓冲也救不回来。

**分模块综合**

| SYNTH_STRATEGY | 综合面积（µm²） | 单元数 | FF | latch | LibreLane ss WNS（ns） | 乘法级 ss（ns） | 累加级 ss（ns） |
| --- | --- | --- | --- | --- | --- | --- | --- |
| DEFAULT | 426,209 | 45,649 | 6956 | 0 | −0.997 | 0.616 | 0.694 |
| AREA 0 | 393,334 | 39,773 | 6956 | 0 | −23.175 | 0.545 | 0.342 |
| AREA 1 | 393,105 | 40,168 | 6956 | 0 | −23.152 | 0.988 | 0.760 |
| AREA 2 | 392,453 | 39,898 | 6956 | 0 | −21.940 | −0.953 | −1.302 |
| **AREA 3** | 429,837 | 58,965 | 6956 | 0 | −2.808 | **2.837** | **2.892** |
| DELAY 0 | 446,740 | 51,068 | 6956 | 0 | −24.285 | 0.395 | 1.428 |
| **DELAY 1** | 438,317 | 49,584 | 6956 | 0 | −25.278 | **1.083** | **2.348** |
| DELAY 2 | 431,241 | 48,140 | 6956 | 0 | −24.398 | 0.961 | 2.226 |
| DELAY 3 | 440,424 | 50,571 | 6956 | 0 | −25.337 | 0.722 | 1.385 |
| **DELAY 4** | 528,279 | 64,082 | 6956 | 0 | −2.616 | **2.081** | **2.624** |

推荐的几种（两组的 AREA 3、DELAY 4，分模块的 DELAY 1）里，其他几类寄存器到寄存器路径都不紧（ss、插缓冲后）：影子寄存器装入和 drain 广播 +3.4 ～ +7.2 ns，斜向寄存器 +7.6 ～ +8.9 ns，PE 控制和读出控制 +6.0 ～ +8.1 ns，输出端口 +6.1 ～ +6.3 ns。

从输入端口出发的路径（几乎都是 rst_n，要驱动约 2000 个同步复位端）在 AREA 0～2、DELAY 0～3 上是 −2 ～ −4.6 ns，其中包括 DELAY 1（−4.48 ns）。原因是这几种策略的网表里 rst_n 没有缓冲树，而我这个不放置的 repair_design 没有替它建树（例如整体展平的 DELAY 0，一个 buf_8 带了 1367 个负载）；AREA 3 和 DELAY 4 自己在综合时插了缓冲，所以是 +3 ～ +5 ns。布局后的 repair_design 会按位置建缓冲树，我判断这是估算方法的局限，不是设计问题，第 5 步核对。

ff corner 布局前 hold 最差 −0.039 ns，是理想时钟下的短路径，后端会修。

完整的列（tt / ff、slew 和 cap 计数、每类路径的起点终点）在 `flow/explore_summary.csv`、`flow/explore_dfl_summary.csv` 和 `reports/syn_*/sta_summary.txt`。

## 2. FF 数核对

电脑端按 RTL 算的预期（ISSUES 第 9 条）：不合并 6956，合并后约 6661。

- 整体展平：6661，正好等于合并后的预测。控制 FF 剩 61 个：clr_out 15、en_out 15 + en_in 1（接口的 valid_q）、last_out 15、last_q 15，即每条对角线一份；读出控制的 16 级延迟链也并进了 last 链，只剩 6 个 FF。
- 分模块综合：6956，正好等于不合并的预测（每个 PE 100 个 FF，最右列 a_out、最下行 b_out 共 128 个在展平后删掉）。

## 3. 关键路径从哪里出发

- 两组的最差寄存器到寄存器路径都在 PE 里：乘法级起点是上游 PE 的 b_out（或 a_out）寄存器，终点是 prod_q；累加级是 acc 自己的进位链。**不是从合并后的 en、clr 出发**。
- 从合并后的控制 FF 出发的最差路径（整体展平）：`last_q` → 256 个 `sh` 使能端，插缓冲后 ss 余量 +3.36 ns（AREA 3）、+4.66 ns（DELAY 4）；不插缓冲是 −6.1 ns。布局后这几条网络要跨整条对角线走线，第 5 步要重点看。分模块综合没有合并，这个问题不存在。

## 4. 推荐的 3 种策略和芯片尺寸

按“分模块综合”的布局前余量（乘法级、累加级取小）排序，前三是 AREA 3（2.837）、DELAY 4（2.081）、DELAY 1（1.083）。AREA 3 和 DELAY 4 也是规格指定必跑的两种。

芯片尺寸：核心面积 = 综合面积 / 0.6，加 LibreLane 默认边距（上下各 10.88 µm、左右各 5.52 µm），正方形，向上取整到 5 µm。

| 策略 | 综合面积（µm²） | 芯片边长（µm） | 芯片面积（mm²） | 核心利用率 |
| --- | --- | --- | --- | --- |
| AREA 3（分模块） | 429,837 | 865 | 0.748 | 0.597 |
| DELAY 4（分模块） | 528,279 | 955 | 0.912 | 0.600 |
| DELAY 1（分模块） | 438,317 | 875 | 0.766 | 0.595 |

如果坚持整体展平：取 AREA 3、DELAY 4、DELAY 3（乘法级 −0.954，第三好），芯片 835、920、840 µm。

规格的面积预估是单元 0.40 ～ 0.50 mm²、芯片 0.7 ～ 0.85 mm²，两组都落在范围内（DELAY 4 分模块的芯片 0.91 mm² 略超）。

## 5. 文件

- `flow/config_explore.json`、`flow/config_explore_dfl.json`：两组筛选的配置
- `flow/explore_summary.csv`、`flow/explore_dfl_summary.csv`：每种策略一行
- `flow/logs/<run>.exit`、`<run>.tail.txt`：退出码和日志末尾（完整日志在 /mnt/project-files/npu-array-v0/）
- `reports/syn_flat_<策略>/`、`reports/syn_dfl_<策略>/`：synth_stat.rpt、resolved.json、metrics.json、sta_summary.txt
- `scripts/prelayout_sta.py`：布局前分类 STA（原始和只插缓冲两种）；`scripts/explore_summary.py`：汇总表；`scripts/package_synth.py`：生成 reports/
- `scripts/summarize_array.py`：签核汇总脚本，从 v1/scripts/summarize_v1.py（main c3c380c）复制，读 `flow/logs/<run>.exit`，找不到就判不通过（fail_reasons 写 exit_missing）；第 5 步开始用
