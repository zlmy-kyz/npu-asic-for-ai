# 阵列 v1 结果（云端）

RTL：`array_v0/rtl/`，提交 `7a300d0`，没有改过。规格 v1.3，按提交 `4758248` 做。运行 `n8_r3`。

## 结论

**10 ns（100 MHz）签核通过。** 签核定义的每一项都是 0，由 `scripts/judge_v1.py` 判断（{{NITEMS}} 项，`reports/n8_r3/verdict.txt`）。综合网表和最终网表都证明和 RTL 等价，门级仿真全部通过。

| 项 | 结果 |
| --- | --- |
| 签核频率 | 100 MHz（10 ns） |
| 最差 setup / hold | {{SETUP}}（{{SETUPC}}）/ {{HOLD}} ns（{{HOLDC}}） |
| 原始 skew 最差 | {{SKEW}} ns（{{SKEWC}}），上限 0.5 |
| 综合面积 / 触发器 | 0.559 mm² / 6956 |
| 芯片边长 / 利用率 | 1082 µm / {{UTIL}} |
| 全流程次数 | 3 次（上限 4 次）。前两次没过，原因见 ISSUES 第 24、26、27 条 |

外推 fmax 只作参考，不是签核结果：{{FMAX}}。

## 签核各项

{{ITEMS}}

max fanout 和 IR drop 只记录：{{RECORDS}}。

用 N = 8 的版图另做了 5 个反例（短路、断路、电源断开、hold 和 setup 不确定度改错），都抓到，在 `reports/neg_n8/`。

## 9 个 corner

不确定度 setup 0.25、hold 0.10 ns，布局布线和签核相同；签核脚本从每个 corner 的最差路径报告里读出来核对过。降额 ±5%。

{{CORNERS}}

时钟到达是不含不确定度和降额的原始值。每个 corner 最早和最晚的触发器在 `reports/n8_r3/sta/<corner>/clock_arrival.rpt`，电脑端估 hold 不确定度够不够用这 9 份。

最慢的路径：{{SETUPPATH}}
hold 最差的路径：{{HOLDPATH}}

## 面积和密度

{{AREA}}

{{DENSITY}}

## 网表验证

{{FUNC}}

## 耗时

{{TIME}}

## 限制和要说明的

- **填充金属的寄生没有算进时序**（规格已写明）。hold 的 0.10 ns 不确定度主要就是留给它的。
- **Metal2 密度只比下限高 0.41 个百分点**（35.41%，下限 35%）。PE 里 Metal2 剩下的合法空地很少，余量不大；以后改布局要先查这一项。
- **填充脚本改过一处：** 某一层填不够时，填充块间距用 IHP 手册的 0.42 µm，不再用 0.6 µm。结果由 PDK 的规则文件查过（ISSUES 第 26 条）。
- **布线工具查天线比 KLayout 松一点：** 它不数单元引脚里的 Metal1。流程里加了一步，按严 5% 的上限补修（ISSUES 第 27 条）。
- **第 3 次不是从头跑的：** 综合到详细布线用第 2 次的结果，后面的步骤全部重做。流程是确定的，这一段的设置没有变。
- **LVS 的顶层不是 netgen 比的：** netgen 比完了每种单元，顶层在限时内没有结论；顶层用规格写的备用办法 `lvs_top.py` 比（ISSUES 第 25 条）。
- **利用率 {{UTIL}} 是收过边的核心区算的：** 核心区四周各收进 36 µm 给填充留地方，芯片边长没有变（ISSUES 第 24 条）。

## 文件

- `gds/n8_r3/`：填充前后的 GDS、综合网表、最终网表（带和不带电源脚）、DEF、SDC、3 份 SPEF，`SHA256.txt` 是解压后的校验和
- `reports/n8_r3/`：判决、9 个 corner 的最差路径和时钟到达、没有约束的端点、没有寄生的线、各项 DRC 和 LVS 的结果
- `reports/formal/`、`reports/gls/`：等价和门级仿真的日志，开头是网表的 sha256
- 各层密度的原始输出在 `reports/n8_r3/density.txt`
- `reports/n8_r1/`、`reports/n8_r2/`：前两次没过的证据
- 数据表由 `scripts/write_results.py` 按 `scripts/results_template.md` 从报告生成
