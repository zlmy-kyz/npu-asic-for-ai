# 阵列 v0 流程问题与决策记录

格式与 PE v1 相同：现象 → 原因 → 处理（或待定）。规格正文没有改。第一节由电脑端写，第二节由云端（duet）接着写。

# 一、RTL 与验证（电脑端）

## RTL 决定

1. **顶层数组端口用 packed 数组，不用规格表里的 `in_a[N]` 写法**
   - 原因：`in_a[N]` 在 SystemVerilog 里是 unpacked 数组端口，综合后的网表只有一维向量，测试台和形式等价就得写两套接口。
   - 处理：`in_a`、`in_b`、`out_c` 声明成 `[N-1:0][W-1:0]`，第 i 个元素在 `[i*W +: W]`，和网表的端口形状一致。宽度和含义与规格相同。端口上没有写 `signed`：packed 数组的 `signed` 只对整个向量有效，元素进 `pe_os` 的 signed 端口后按补码解释。

2. **`pe_os` 没有 `acc` 输出端口**
   - 阵列只通过 `sh` 读结果，`acc` 引出来也没有地方接，所以改成内部信号。乘加部分和 `v1/rtl/pe.sv` 逐行相同（diff 核对过）。

3. **读出控制的延迟链是 2N = 16 级，`out_valid`、`out_row`、`drain` 各自再打一拍**，合起来是规格的 17 拍，延迟链带复位（规格 v0.1 的说明）。

4. **参数范围 N ≥ 2**。N = 1 时 `out_row` 的位宽是 0，不支持。

5. **两个断言放在 `tb/pe_array_sva.sv`，用 `bind` 接到 RTL 上**
   - 这样 `rtl/` 里没有任何仿真代码，综合不需要靠宏去屏蔽。
   - 断言失败时计数并打印第一条，不中止仿真；测试台要求每个测试的计数为 0，A9 除外（它故意违规，要求计数不为 0）。

6. **acc 不复位的版本只有一个文件** `rtl_var/noreset/pe_os.sv`，用来替换 `rtl/pe_os.sv`，其余文件共用 `rtl/` 里的。它同样跑过 A2～A10。

## 验证中碰到的问题

7. **断言在第一次复位之前误报**
   - 现象：第一次运行，所有测试都报 `last_q` 和 `drain` 同时为 1，次数固定，数据全对。
   - 原因：仿真让寄存器从随机值开始（用来暴露漏掉的复位），第一次复位之前的随机值也被检查了。
   - 处理：断言从第一次复位之后才开始检查。

8. **断言计数在测试之间累加**
   - 现象：A10 报断言失败，但它自己没有违规。
   - 原因：计数器在整次仿真里一直累加，A9 故意触发的次数算到了后面的 A10 头上。
   - 处理：每个测试只看自己开始之后的增量。改完后 A10 通过，改错 RTL 是被哪个用例抓到的也才准确。

## 验证结果

Verilator 5.054 + cocotb 2.1.0，`bash tb/run_all.sh` 一条命令重跑全部，日志在 `tb/logs/`，汇总在 `tb/logs/summary.txt`。每个测试的每一拍都核对 `out_valid`，有效时核对 `out_row` 和整行 `out_c`；`in_valid = 0` 的拍，其余输入（含 in_first、in_last）都是随机值。

| 项目 | 结果 |
| --- | --- |
| lint（`-Wall`） | N = 2、3、8 和 acc 不复位版都是零 warning |
| N = 8 | A2～A10 全过；A10 是 1000 个块，348509 拍，8000 行逐行比对 |
| N = 3 | A1～A10 全过 |
| N = 2 | A2～A10 全过 |
| acc 不复位版，N = 8 | A2～A10 全过 |
| 延迟（A3） | K = 8 和 K = 576 都是 L + 18 出第一行、L + 25 出最后一行，和规格时序表一致 |

规格时序表手算的拍数和 RTL、黄金模型全部对上，没有需要改的地方。

**故意改错的 RTL**（N = 8，A10 取 20 个块；由 `tb/mutants.py` 从当前 RTL 生成）：

| 改错 | 抓到它的用例 | 怎么抓到的 |
| --- | --- | --- |
| m1 第 N−1 行斜向延迟少 1 拍 | A2～A10 | 数据错 |
| m2 last 不往右传 | A2～A10 | 数据错 |
| m3 影子寄存器从累加器输出取值 | A4～A8、A10 | 数据错；A2、A3 抓不到，因为后面没有紧跟的块 |
| m4 读出顺序颠倒 | A2～A10 | `out_row` 错 |
| m5 drain 末尾多一拍 | A2、A4～A9 | 只有断言报错，数据都对，和规格说明一致 |
| m6（加做）延迟链不复位 | A2～A4、A8 | 多出无效的 `out_valid` |
| m7（加做）in_last、in_first 不和 in_valid 相与 | A2～A10 | `out_row`、`out_valid` 错 |
| m8（加做）读出晚一拍 | A2～A10 | `out_valid` 时刻错 |

## 交给云端时要注意的

9. **触发器数量可以用来核对综合结果**（按 RTL 算出来的，没有用综合工具验证）
   - N = 8 时共 **6956** 个：PE 6272，斜向 532，接口 131，读出控制 21。PE 部分是 64 × 100，减去最右一列 `a_out` 和最下一行 `b_out` 共 128 个没有去处的触发器。
   - 如果 Yosys 合并了等价的触发器，会少到约 **6661** 个。原因是 en、clr、last 在 PE(i,j) 里只取决于 i + j，同一条对角线上的这些触发器完全等价，也和斜向链、读出延迟链的前几级等价；控制触发器会从 356 个减到 61 个。

10. **上面这种合并可能影响时序**
    - 合并后一个 `en_out` 或 `clr_out` 要驱动同一条对角线上最多 8 个 PE 的 acc，连线会跨过整个阵列。功能不变，形式等价也不受影响。
    - 待定：先看综合和布线结果。如果关键路径的起点是合并后的 en、clr，可以让综合保留各 PE 自己的控制触发器再比较一次。同样，如果以后要给 `drain` 每行复制一个寄存器，也要防止它们又被合并。

11. **门级仿真的入口已经写好，但只验证了一半**
    - `tb/Makefile` 的 `GLS=1` 沿用 v1 的写法（Icarus + sky130 功能模型）。门级仿真归云端，电脑端没有跑真实网表，只用 RTL 代替网表跑通了测试台这一侧；真实网表和 Icarus 这一侧由云端确认。
    - 用法：`make GLS=1 NETLIST=... A10_BLOCKS=100 TESTS=a03,a04,a07,a10`。不要用 cocotb 自带的 `COCOTB_TEST_FILTER` 写 `a03|a04`：它的 Makefile 没加引号，`|` 会被 shell 当成管道。A10 的前 100 个块和完整回归的前 100 个块相同。A1 需要 N = 3 的网表。
    - A9 在门级跳过，因为网表里没有断言。
    - A7 含 K = 131073 的回绕块，约 13 万拍，在 64 个 PE 的网表上会比较慢，建议和其他用例分开并行跑。

# 二、后端（云端）

按 commit `7a300d0` 跑。第 4 步综合筛选（第 12～17 条）、第 5 步首点（第 18～26 条）、第 1 轮（第 27～32 条）、第 1 轮重跑（第 33～37 条）。数据见 RESULTS_array_v0.md。

## 第 4 步：综合筛选

12. **第一次 SynthesisExploration 的 STA 没跑起来**
    - 现象：10 种综合都成功，STAPrePNR 报 `FileNotFoundError: 'sta'`，退出码 1。
    - 原因：我用 `docker exec bash -c` 进容器，没走登录 shell，PATH 里没有 /foss/tools/bin。
    - 处理：改用 `bash -lc` 重跑，退出码 0。只是我这边的调用方式问题，和设计无关。

13. **LibreLane 报的布局前 WNS 被没插缓冲的大扇出网络主导，不能直接拿来排序**
    - 现象：整体展平时 AREA 3 ss −6.1 ns，DELAY 0～3、AREA 0～2 是 −36 ～ −41 ns。
    - 原因：AREA 3 的最差路径是合并后的 `last_q` 经一个 nand2_1 驱动 256 个 `sh` 使能端（slew 12 ns）；其他策略还有 rst_n、drain 这类网络。只有 AREA 3 和 DELAY 4 的 ABC 脚本自己插缓冲。
    - 处理：写了 `scripts/prelayout_sta.py`，对网表做一次不放置的 `buffer_ports` + `repair_design`（连线长度为 0），再按终点分类报寄存器到寄存器余量。策略按乘法级、累加级的最差值排序。这仍是估算，只用于筛选。

14. **整体展平综合让 PE 的乘法级、累加级布局前慢了约 2.7 ns**
    - 现象：AREA 3 整体展平，ss 插缓冲后乘法级 +0.089 ns、累加级 +0.311 ns；同样的 RTL 先按模块综合再展平，是 +2.837 / +2.892 ns。PE v1（单个 PE，整体综合）布局前是 +2.09 ns。DEFAULT 和 AREA 0～2 整体展平后累加器变成行波进位（ss 24 ns），分模块综合时没有这个问题。
    - 原因（推断）：ABC 面对 5 万多个门的整张网表，映射结果比对单个 PE 差。我没有再往 ABC 内部查。
    - 处理：建议第 5 步起用 `SYNTH_HIERARCHY_MODE: deferred_flatten`（加 `SLANG_ARGUMENTS: --keep-hierarchy`，否则 Slang 先展平了，设置不生效）。每个 PE 单独综合，最后展平成一个网表，布局布线仍是扁平的，不做硬宏。代价：综合面积 +7%（AREA 3：429,837 对 401,317 µm²）。
    - 待定：规格写的是“64 个 PE 和外围逻辑一起综合、布局布线”，分模块综合算不算“一起综合”要用户定，所以第 5 步等确认后再跑。

15. **等价控制 FF 的合并（第 9、10 条）**
    - 整体展平：FF 6661，控制 FF 356 → 61，和第 9 条的预测一致。最差路径不从合并后的 en、clr 出发；从合并后控制 FF 出发的最差路径是 `last_q` → 影子寄存器使能，插缓冲后 +3.36 ns（AREA 3）。这条网络布局后要跨整条对角线，整体展平时第 5 步要看。
    - 分模块综合：FF 6956，没有合并，第 10 条的担心不存在。

16. **rst_n 在部分策略上的布局前余量为负**
    - 现象：AREA 0～2、DELAY 0～3（两组都是）从 rst_n 出发的路径 −2 ～ −4.6 ns，包括推荐的 DELAY 1（分模块，−4.48 ns）。
    - 原因：这些网表里 rst_n 没有缓冲树，第 13 条的不放置 repair_design 也没替它建，一个缓冲器带上千个负载。
    - 处理：判断是估算方法的局限，布局后的 repair_design 会按位置建树。第 5 步核对 DELAY 1 的 rst_n 路径。

17. **签核脚本**
    - `scripts/summarize_array.py` 从 v1/scripts/summarize_v1.py（main c3c380c）复制，改了两个综合列名；`flow/logs/<run>.exit` 缺失时判不通过，fail_reasons 写 `exit_missing`（原来写 `exit`）。用 v1 的 a3_t9 报告试过：有 .exit 时 YES，去掉 .exit 时 no / exit_missing。

## 第 5 步首点：10 ns 三组（规格 v0.3，`f0d9109`；RTL `7a300d0`）

18. **规格表的变量在 LibreLane 3.1.0.dev8 里都生效**
    - 参考项目用的是 3.1.0.dev3，这里是 dev8（镜像 IIC-OSIC-TOOLS 2026.12，OpenROAD 26Q4-3689，Yosys 0.71）。PDK 同为 sky130A、sky130_fd_sc_hd。
    - 规格表的 17 个变量逐个在三次运行的 resolved.json 里核对过，值和配置一致：LAYERS_RC（min / nom / max 三组 5 层）、SIGNAL_WIRE_RC_LAYERS、CLOCK_WIRE_RC_LAYERS、PNR_CORNERS、PL_TIMING_DRIVEN、RUN_POST_GRT_DESIGN_REPAIR、RUN_POST_GRT_RESIZER_TIMING、PL / GRT 的 setup、hold 余量 4 个、DESIGN_REPAIR / GRT_DESIGN_REPAIR 的 SLEW / CAP_PCT 4 个、MAX_SLEW / MAX_CAP_VIOLATION_CORNERS。后两个在源码里是由 checker 动态生成的变量名，dev8 默认值仍是 `[""]`（等于不查）。
    - **改名的**：`FP_PIN_ORDER_CFG` 在 dev8 改为 `IO_PIN_ORDER_CFG`，旧名还能用（自动映射，日志里报 deprecated）。配置里已改成新名。规格表本身没有用到改名的变量。

19. **管脚文件里写注释，流程在管脚放置那一步退出**
    - 现象：三组都在 `Odb.CustomIOPlacement` 退出：`identifier/regex '#' requires a direction to be set first`。
    - 原因：pin_order.cfg 里以 `#` 开头的行是方向标记（`#N`、`#W`），不能当注释用。
    - 处理：删掉注释行重跑。白跑了约 2 分钟。

20. **标定组在 865 µm 芯片里布不下**
    - 现象：标定组全局布线后利用率 0.88，`GRT-0232 Routing congestion too high`，退出码 2（49 分钟）。记录在 `flow/failed/`。
    - 原因：按真实线电容修时序和 slew，插的缓冲器是默认组的 3 倍多（布局后单元面积 +18%）。按“综合面积 / 60%”定的芯片对标定组不够。
    - 处理：按 TASK 第 4 步“放大一档”，一档取边长 +5%：910 µm 预计利用率 0.79 还超，取第二档 955 µm，布完 0.724。三组芯片尺寸因此不同（默认、调参 865，标定 955），比较时要注意。
    - 待定：默认、调参两组布完的利用率 0.752、0.765，也超过 75%，按规则应放大一档重跑，这次没有重跑；以后的扫描是否统一用 955 µm，等用户定。

21. **标定组只剩时钟输入线的 3 条 slew 违例**（新坑，参考仓库里没有）
    - 现象：ss 三个 corner 各 3 条，同一根线：`clk` 端口、`clkbuf_0_clk/A` 和这根线上的天线二极管 `ANTENNA_214`，slew 1.05 ns（上限 0.75）。其余设计 slew、cap 都是 0。
    - 原因（推断）：时钟端口在左边，时钟树根缓冲器放在芯片中间附近，中间约 400～500 µm 的线由 SDC 里假设的外部驱动（inv_2）直接带。repair_design 不处理时钟网络，CTS 也不在端口和根之间插缓冲器。
    - 处理：没有改，这次只跑规格表的设置。可选的改法（都是后端设置，不改 RTL）：把 clk 放到靠近芯片中心的边中点；或在 CTS 前给 clk 端口加一个输入缓冲器并放在端口旁边。需要加规格表以外的设置，先问用户。

22. **默认、调参两组的 hold 违例都从输入端口出发，只在 ss**
    - 现象：默认 107 条、调参 95 条，寄存器到寄存器为 0；nom_ss、max_ss 有，ff 没有。
    - 原因（推断）：SDC 的输入延迟 2 ns 同时作为最小延迟，而 ss 下时钟到寄存器要 2.6～3.2 ns，数据比时钟先到。参考仓库 B6 是同一类问题，但它出现在 ff。
    - 处理：标定组的 hold 余量（0.15 / 0.1 ns）已经修掉，hold 全正。

23. **天线修复每一轮都整盘重做详细布线，单次运行接近 3 小时**
    - 现象：三组并行（4 核），默认 181 分钟、调参 184 分钟、标定 147 分钟；详细布线分别 132、138、75 分钟。默认、调参两组布完还剩 1 条天线违例，LibreLane 插二极管后又做了一次完整的详细布线。详细布线日志有缓冲，进度长时间不动，不是卡死。
    - 处理：TASK 说单次全流程超过 3 小时要先停下来说明。默认、调参两组略超，已经跑完。扫描缩减的建议写在 RESULTS 第 5 步首点一节末尾，等用户决定。

24. **`DRT_ANTENNA_REPAIR_MARGIN` 在 dev8 仍然不起作用**
    - dev8 的 `scripts/openroad/drt.tcl` 在详细布线后修天线时读的是 `GRT_ANTENNA_REPAIR_MARGIN`；`DRT_ANTENNA_REPAIR_MARGIN` 声明了但没人读。和参考仓库 D4 一样。这次三组天线都是 0，没有用到。

25. **sky130 的 `diode_2` LEF 写了栅面积，天线检查可能偏乐观**
    - 核对：本机 PDK 的 `sky130_fd_sc_hd__diode_2` 有 `ANTENNAGATEAREA 0.434700`，和参考仓库 D2 一样。三组都插了二极管（161、332、283 个），所以“天线 0”有可能少报。
    - 处理：还没做。改法是只改给流程用的 LEF 拷贝（删掉这一行），或签核时另用 KLayout 从 GDS 几何算一次天线，并拿一个已知有违例的版图当反例。这会改签核方法，先问用户。

26. **每微米电容核对**
    - 用标定组布完的版图拟合（`scripts/rc_fit.py`，方法同规格表）：规格表预测的总电容比实际高 2.1%～3.2%（min / nom / max），met3 的表值偏高约 21%，其余层差 1%～5%；中位误差 5.1%～5.6%，和拟合值的 5.3%～5.9% 相当。默认组的版图拟合结果更接近表（总电容差 0.3%）。
    - 处理：差得不多，规格表的值继续用。数据在 `reports/a3_c10/rc_fit.json`。

## 第 1 轮：AREA 3、10 ns、955 µm（规格 v0.4，`592add5`；RTL `7a300d0`）

27. **首点的“天线 0”是漏报**（第 25 条的验证）
    - 现象：用 `scripts/make_diode_lef.py` 生成的 LEF 拷贝（只删 diode_2 的 `ANTENNAGATEAREA`）对首点三组的最终 DEF 重跑 `check_antennas`：a3_d10 8 条、a3_t10 10 条、a3_c10 8 条，都在 met3、met4，最多超限 2.14 倍。用 PDK 原来的 LEF 重跑仍是 0，说明差别只来自这一行。
    - 原因：二极管的“栅面积”被算进分母，天线比算小了。和参考仓库 D2 一样。
    - 处理：第 1 轮起流程用这份 LEF 拷贝（`CELL_LEFS`），PDK 不改。脚本先切出 diode_2 的 MACRO 段再删，删掉的必须正好 1 行，其他 1313 处 `ANTENNAGATEAREA` 不变，否则报错退出（参考仓库 D12 的教训）。

28. **首点 clk 在左下角，到时钟树根缓冲器 900 多微米**（用户推断的核实）
    - 从首点三组的最终 DEF 读：clk 端口在 (0.3, 14～15) µm，根缓冲器在芯片中心附近，布线长 891～945 µm。
    - 处理：v0.4 的管脚顺序把 clk 放到左边中间 (0.3, 449.1)，布线长 523～549 µm，两组都没有时钟输入线的 slew 违例，没有加缓冲器。

29. **`--from` 续跑会接到第一个同名步骤上**
    - 现象：想先跑到 CTS、看完再用 `--run-tag <同一个> --from OpenROAD.STAMidPNR` 接着跑，结果从 CTS 之前的第一个 STAMidPNR（全局布局之后）开始，又把 RepairDesignPostGPL、DetailedPlacement、CTS 在已经做过 CTS 的设计上跑了一遍。
    - 原因：Classic 流程里 STAMidPNR 出现好几次，`--from` 取第一个。
    - 处理：发现后立即停掉，删掉这两个运行从头跑全流程（到 CTS 只要 6～9 分钟，结果和先跑的 CTS 一致）。以后续跑要用流程里只出现一次的步骤 id，或者参考仓库 F5 的做法：新运行加 `-i <上一步>/state_out.json`。

30. **天线修复插的二极管让一根输入线超 slew**（新坑；参考仓库 B5 是同一类）
    - 现象：标定组签核只差 13 条 max slew（只在 max_ss）：`in_a[52]` 的输入缓冲器（buf_2）到接口寄存器 `a_q[52]` 这根线，详细布线修天线时前后插了 11 个二极管，slew 0.80 ns。
    - 原因：详细布线阶段的天线修复在所有修时序、修设计规则的步骤之后，插二极管加的负载没有步骤再修。改正 LEF 以后要修的天线变多（首点标定组 8 条漏报，这次布完一遍 58 条），详细布线重做了 3 次。
    - 处理：没有改。用户允许在这种情况下把 `GRT_ANTENNA_REPAIR_MARGIN` 调到 20，让二极管在全局布线阶段插好；建议下一次标定组重跑时用上，等用户确认。

31. **时钟树第二级两个 clkbuf 超 max cap 0.5%～1.6%**
    - 现象：标定组 `clkbuf_2_0_0_clk`、`clkbuf_2_1_0_clk` 输出 0.203、0.201 pF（上限 0.200），max 寄生的 tt、ss、ff 三个 corner 都报。调参组同样位置 3 条。
    - 原因（推断）：CTS 按估算的线电容分级，布线后实际线电容略大；repair_design 不改时钟网络。
    - 处理：没有改。可选：设 `CTS_MAX_CAP`（dev8 有这个变量）略小于 0.2 pF，比如 0.18。这是规格表以外的设置，先问用户。

32. **调参组在 955 µm 下 setup 转正，但 hold 和 slew 不干净**
    - 首点 865 µm max_ss setup −0.343，这次 955 µm +0.329；hold 52 条违例（都从输入端口出发，ss），slew 最多 299 条，cap 3 条。说明首点里标定组领先的一部分来自芯片更大，但调参组在 slew、hold 上仍然明显差。

## 决策汇总（第 1 轮）

| 问题 | 决定 | 理由 |
| --- | --- | --- |
| 要不要在 clk 端口旁加缓冲器 | 不加 | 跑到 CTS 估算 max_ss slew 0.725 ns，没超；同一估算方法在首点上偏悲观（估 1.28，实测 1.05）。布完线两组都没有 clk 的 slew 违例 |
| 要不要把 GRT_ANTENNA_REPAIR_MARGIN 调到 20 | 这轮没调 | 第 1 轮两组同时启动，修天线要不要重做到详细布线才知道；调了要重跑，规格规定两组都没签核就停下报告 |
| 两组都没签核 | 停在第 1 轮，没进第 2 轮 | 规格 v0.4 运行计划 |
| 管脚和端口对不上时 | 报错（`ERRORS_ON_UNMATCHED_IO: both`） | 防止管脚文件漏写端口时静默放到默认位置 |

## 第 1 轮重跑：标定流程 v0.5（`f13914b`；RTL `7a300d0`）

33. **dev8 布线前后的步骤顺序和 dev3 一样，插二极管在修 slew 之后**
    - 从运行目录读：GlobalRouting → CheckAntennas → RepairDesignPostGRT → DiodesOnPorts → RepairAntennas → ResizerTimingPostGRT → STAMidPNR → DetailedRouting（含天线修复循环）。dev8 比 dev3 多一步 CheckAntennas，其余相同。
    - 补充：第 1 轮那根线上的 11 个二极管不是 RepairAntennas 插的，而是 DetailedRouting 里的天线修复循环插的（r1_c10：RepairAntennas 后 275 个，详细布线后 452 个）。这一步之后没有任何修 slew、cap 的步骤。

34. **GRT_DESIGN_REPAIR_MAX_SLEW_PCT / CAP_PCT 40 加天线余量 20，slew 清零**
    - r2_c10 的 9 个 corner max slew 都是 0（r1_c10 max_ss 13 条）。全局布线阶段插的二极管从 275 个变成 462 个，详细布线后的天线违例从 58 条变成 40 条。和参考项目“从 30 改到 40 修好”的经验一致。

35. **CTS_MAX_CAP 在这个设计上不起作用**（新坑）
    - 现象：设 0.18 pF，日志里是 `configure_cts_characterization -max_cap 1.8e-13`，单位确认是 pF、确实传进去了；但时钟树和不设时完全相同（904 个缓冲器，第二级 4 个 clkbuf 的负载一模一样）。另只跑到 CTS 试 0.12 pF，也完全相同。最终剩下的 2 条 cap 仍是第二级的 clkbuf（0.206、0.202 pF）。
    - 原因：dev8 的变量说明写的是“CTS 特性化时测试的最大电容”，只限制缓冲器特性化表的范围；树的上几级是按 sink 分布建的 H 树，长线直接挂在 clkbuf_16 上，不受它约束。CTS 之后的 repair_design 又不碰时钟网络。
    - 处理：只跑到 CTS 试了 `CTS_CLK_MAX_WIRE_LENGTH: 400`（dev8 在 CTS 后调 `repair_clock_nets -max_wire_length`）：5 根长时钟线上加了 9 个缓冲器，第二级负载估算从 0.23 pF 降到 0.02 pF，估算 cap 违例 4 → 0。规格表以外的设置，等用户决定。

36. **详细布线的天线修复 3 轮到上限，留下 2 条**
    - 现象：40 → 1 → 1，第 3 轮后最终检查 2 条（met4 超限 1.05 倍、一根 nand2 输入线 mcon 超限 1.25 倍）。LibreLane 在这时不报错，只在签核脚本里判不通过。
    - 原因：`DRT_ANTENNA_REPAIR_ITERS` 默认 3（dev8 源码）。
    - 处理：没有改（不在 v0.5 允许调的四个变量里，而且规格规定有 slew、cap 以外的项不过就停）。建议 6 轮，参考仓库 D3 就是这样修掉最后 1 条的。

37. **按规格停在重跑**
    - 规则：只剩 slew 或 cap、且最差 corner 不超过 20 条，才能在四个变量里再调一次。这次 cap 2 条符合，但还有 2 条天线违例，不符合；而且四个变量里能影响时钟树 cap 的只有 CTS_MAX_CAP，已经证明不起作用。所以没有再调，也没进第 2 轮。

## 第 1 轮再跑：标定流程 v0.6（`6ea2f2b`；RTL `7a300d0`）

38. **CTS_CLK_MAX_WIRE_LENGTH 400 消掉了时钟树 cap 估算违例，但 skew 大约翻倍**（按规格先报告，没跑完整流程）
    - 现象：`r3_c10` 只跑到 CTS（`config_r3_c10.json`，退出码 0，403 s）。`repair_clock_nets` 找到 5 根长线，加了 9 个缓冲器：clk 输入口 1 个 buf_6，4 根第二级时钟网络上各串 1 个 buf_12 和 1 个 buf_16。第二级负载估算 0.23 → 0.02 pF，cap 估算违例 4 → 0（`flow/logs/cts_cap_r3_c10.txt`）。
    - 同一份 CTS 后的 odb，按布局估算寄生、传播时钟，三个 corner（`flow/cts_skew_check.tcl`，结果在 `flow/logs/cts_skew_r2_vs_r3.txt`）：

      | corner | 时钟延迟 r2 → r3（ns） | 原始 skew r2 → r3 | setup skew（含 0.25 不确定度） |
      | --- | --- | --- | --- |
      | tt | 1.346～1.546 → 1.364～1.757 | 0.200 → 0.393 | 0.373 → 0.564 |
      | ss | 2.336～2.677 → 2.383～3.060 | 0.341 → 0.678 | 0.461 → 0.792 |
      | ff | 0.929～1.068 → 0.938～1.208 | 0.139 → 0.270 | 0.336 → 0.465 |

    - 原因（推断）：这些缓冲器是 CTS 建完树以后才加的，不再做平衡；同一根网络上，离驱动远、经过新缓冲器的那部分 sink 晚了，近处的没变。
    - 处理：按 v0.6“skew 明显变差就先报告”停下，没有跑完整流程，也没进第 2 轮。

39. **另外两种取值都不行**（诊断用，只跑到 CTS）
    - CTS_CLK_MAX_WIRE_LENGTH 600、800：没找到超长的线，一个缓冲器都没加，时钟树和 r2 完全相同，cap 估算违例仍是 4 条。所以这个变量在 400 附近有一个跳变，400 以上不起作用。
    - CTS_DISTANCE_BETWEEN_BUFFERS 400（不在可以自己调的五个变量里，只做诊断）：CTS 建了 936 个缓冲器（r2 是 904），ss skew 0.410、最大延迟 3.082 ns；但 cap 估算违例变成 5 条，第二级 4 个 clkbuf 0.41～0.44 pF，根 0.22 pF（`flow/logs/cts_cap_probe_dbb400.txt`），比 r2 还差。

## 第二次重跑的审查（电脑端，`aa0b8ac`，规格 v0.7）

40. **max cap 的 0.2 pF 是流程默认值，不是单元库的上限**
    - 现象：`r2_c10` 剩 2 条 max cap（clkbuf_16，0.206、0.202 pF），tt、ss、ff 的上限都是 0.200。为了清掉它们加时钟线长度上限，skew 约翻倍（第 38 条）。
    - 原因：上限来自 LibreLane 的 `MAX_CAPACITANCE_CONSTRAINT`，默认 0.2，由 `base.sdc` 的 `set_max_capacitance` 加到整个设计，不分单元大小。公开单元库里 clkbuf_16 的 `max_capacitance` 是 ss_100C_1v60 1.017、tt_025C_1v80 1.532 pF。OpenSTA 取 SDC 和单元库里更小的一个，所以报的是 0.2。
    - 处理：用户同意改签核定义（规格 v0.7）：按单元库上限签核，超过 0.2 pF 的只记录；布局布线仍按 0.2 pF 修；`CTS_CLK_MAX_WIRE_LENGTH` 不再设。
    - 待核对：以上数值来自公开仓库，没有在 duet 用的 PDK 里核对过；ff_n40C_1v95 没查到。由 duet 开跑前核对（`TASK.md` 第 5 步）。

41. **审查第 38 条时的三点补充**
    - skew、延迟和原始日志一致。但“cap 估算违例 0”在仓库里没有直接证据：`cts_cap_r3_c10.txt` 只列了原来的 clkbuf，没有 `CAPVIO` 行，也没有新加的 9 个缓冲器的负载；每条第二级支路约 0.22 pF 的负载转到了新缓冲器上。400 已经不用，不必补。以后这类日志把 `CAPVIO` 计数和新缓冲器一起存下来。
    - rst_n 的 setup 不会因为 skew 变大而少 0.33 ns：它从输入端口出发，发射沿不含时钟树延迟，而寄存器收到时钟只会更晚（ss 最早 2.336 → 2.383 ns）。会变差的是寄存器到寄存器，估算 +0.909 → 约 +0.58 ns。
    - dev8 里 `RSZ_CORNERS` 不设时，修时序的步骤用全部 9 个 corner（`steps/openroad.py`），所以 ff 的 hold 也在修；`r2_c10` 的 +0.11 ns 和 `GRT_RESIZER_HOLD_SLACK_MARGIN` 0.1 相符。

## 第三次重跑：v0.7（`88d148f`；RTL `7a300d0`）

42. **开跑前的三项检查都符合**（`TASK.md` 第 5 步）
    - a：PDK（open_pdks `18519922`）里 clkbuf_16 的 X 脚 `max_capacitance`：ss\_100C\_1v60 1.017161、tt\_025C\_1v80 1.531687、ff\_n40C\_1v95 1.953745 pF（ff\_100C\_1v95 2.073679），单位 pF。和规格的预期一致。脚本 `scripts/lib_pin_maxcap.py`，找不到或找到多个就报错（拿 A 脚试过，报错）。
    - b：`scripts/make_signoff_sdc.py` 从 dev8 的 `base.sdc`（sha256 `da0cc2a6ec6e…`）生成 `flow/signoff_v07.sdc`，删掉第 52～54 行，就是那一段 `set_max_capacitance`；脚本核对删掉的正好是这 3 行，别处没有 `set_max_capacitance`，没有加任何行。反例：多一处 `set_max_capacitance`、找不到这一段、这一段出现两次，三种都报错退出。
    - c：用 LibreLane 自己的 STAPostPNR 步骤（`python3 -m librelane.steps run`，同一份 config 和输入）对 `r2_c10` 重跑 9 个 corner（`flow/sta_signoff_check.py`，结果 `flow/logs/sta_signoff_check_r2_c10.txt`）。不改 SDC 时 36 个数和原来的 metrics 完全一样；换签核 SDC 后，setup、hold、slew 27 个数不变，cap 从 max 三个 corner 各 2 条变成 9 个 corner 全 0。反例：签核 SDC 加 `set_load 1.2 [get_nets clknet_2_0_0_clk]`，三个 ss corner 各报 1 条 cap（clkbuf\_2\_0\_0\_clk/X，上限 1.017161，实际 1.263 pF），tt、ff 是 0（上限更大）。
    - 坑：镜像里 PATH 上的 `sta` 是另一个版本，不认 `define_corners`；要用 `/foss/tools/openroad-librelane/bin` 下的，和 LibreLane 用的一样。

43. **签核脚本改成按单元库上限判 cap**
    - `scripts/summarize_array.py`：运行的 `SIGNOFF_SDC_FILE` 是 `signoff_v07.sdc` 时，cap 列是按单元库上限数的（新列 `cap_limit` = lib）；以前的运行是 0.2pF。OpenSTA 取 SDC 和单元库中更小的上限，所以按 0.2 pF 数出 0 条，按单元库也一定是 0 条。
    - 超过 0.2 pF 的条数另起 9 列 `cap02_vio_*` 和 `cap02_vio_worst`，只记录：v0.7 的运行由 `flow/sta_signoff_check.py … cap02` 不设签核 SDC 再跑一次 STAPostPNR，写进 `cap02.json`；以前的运行就是 cap 列本身。
    - 核对：`r2_c10` 仍判不通过（exit + cap + antenna），cap_limit 0.2pF，cap02 最差 2 条。

44. **第一次 r4_c10 在写 GDS 时磁盘满了，从头重跑**（云端环境的问题，和设计无关）
    - 现象：第 59 步 Magic 写 GDS 时 `No space left on device`，LibreLane 进程中断，`.exit`、`.time` 是空文件。之前的步骤都正常：CTS 和 r2_c10 逐字节相同，详细布线天线修复后，按网数 40 → 1 → 1 → 2 → 0，第 4 轮后最终检查 0 条；签核 STA 9 个 corner 的 setup、hold、slew、cap 全干净（max\_ss setup +0.690、hold +0.323 ns）。
    - 原因：云端会话的磁盘配额用完了，旧的运行目录（每个约 5 GB）攒得太多。
    - 处理：删掉已打包过的旧运行目录（a3\_d10、a3\_t10、r1\_t10 和只跑到 CTS 的几个），中断的那份改名 `r4_c10_diskfull` 留作对照，从头重跑 `r4_c10`，让退出码完整。以后同时最多留 4 个完整运行目录。

45. **r4_c10：10 ns 签核通过**
    - 9 个 corner 最差 setup +0.690、hold +0.111 ns；slew 0；cap 按单元库上限 0；DRC、LVS、天线 0；退出码 0。超过 0.2 pF 的 cap 只记录：max tt / ss / ff 各 2 条，就是 r2_c10 那两个第二级 clkbuf_16（0.2056、0.2022 pF，max_ff 0.2061、0.2027）。
    - CTS 后的 DEF 和 r2_c10 逐字节相同；详细布线后天线违例的网 40 条，每轮修完 1 → 1 → 2 → 0（第 47、48 条）。和 r2_c10 比，唯一影响布线的差别就是天线修复轮数 3 → 6。
    - 按规格“10 ns 通过就直接进第 2 轮”，AREA 3 9 ns（`a3_c9`）和 DELAY 4 10 ns（`d4_c10`，1055 µm）用 r4_c10 的设置并行开跑。

## 第三次重跑的审查（电脑端，`fa182df`，规格 v0.8）

46. **`r4_c10` 签核通过，电脑端重算一致**
    - 从 `metrics.json` 重算 9 个 corner：setup 最差 +0.690（max_ss）、hold 最差 +0.111（min_ff），slew、cap、天线、DRC、LVS 都是 0，退出码 0；另外 latch 0、断开的管脚 0、电源网格违例 0、XOR 差异 0，触发器 6956 个。
    - `flow/signoff_v07.sdc` 和 GitHub 上 dev8 的 `base.sdc` 逐行比过（sha256 `da0cc2a6ec6e…` 相同），除两行文件头注释外只少 `set_max_capacitance` 那 3 行。`r2_c10` 到 `r4_c10` 的 resolved.json 只差 `CTS_MAX_CAP`、`DRT_ANTENNA_REPAIR_ITERS`、`SIGNOFF_SDC_FILE` 三项。
    - 用户决定签核频率就定 100 MHz，不再找频率上限（规格 v0.8）。

47. **待 duet 解释：详细布线第一遍的天线违例，`r2_c10` 是 40 条，`r4_c10` 是 71 条**
    - 现象：第 45 条说两次运行影响布线的差别只有天线修复轮数，那么第一遍布线后的条数应该一样，但记录是 40 和 71。修天线之前的二极管数倒是一样（都是 462 个）。
    - 缺的证据：仓库里没有 `r4_c10.tail.txt`，也没有各轮天线条数的日志，电脑端查不到原因。可能只是一次数的是网、一次数的是管脚。
    - 影响：最终检查是 0 条，不影响签核结论；但如果同样的输入布线结果不同，以后比较两次运行时要把这个波动算进去。

## v0.8 之后：第 2 轮、网表验证（`81298b5`；RTL `7a300d0`）

48. **对第 47 条的解释：是计数口径不同，同样的输入布线结果没有变**
    - 原因：详细布线的天线修复循环里，同一个时刻有两种计数。`check_antennas` 报违例的网和管脚（ANT-0002 / ANT-0001），第一遍后是 40 个网、41 个管脚；紧接着 `repair_antennas sky130_fd_sc_hd__diode_2 -ratio_margin 20` 报 GRT-0012“Found 71 antenna violations”。我理解后者是按留了 20% 余量的收紧上限数的（违例数，不是网数），所以更大；这一点没有在源码里核对。第 36 条写的 40 是前一种，我在 r4_c10 的进度和第 44、45 条、RESULTS 里写的 71 是后一种。我把后者改成了前一种。
    - 证据：两次运行在同一步、同一行号的输出完全一样（`flow/logs/r2_c10.antenna.txt`、`r4_c10.antenna.txt`）。

      | 第几轮修复前 | check_antennas 网 / 管脚 | repair_antennas 计数 | 这轮插的二极管 |
      | --- | --- | --- | --- |
      | 1 | 40 / 41 | 71 | 101 |
      | 2 | 1 / 1 | 4 | 7 |
      | 3 | 1 / 1 | 3 | 3 |
      | 4（只有 r4_c10） | 2 / 2 | 3 | 12 |
      | 修完 | r2_c10 2 / 2；r4_c10 0 / 0 | — | — |

    - 另外核对：把两次运行详细布线日志的前 2436 行去掉时间、内存、耗时以后逐行比较，只有文件头的日期不同，线长、通孔数、每轮 DRC 违例数都一样。CTS 后的 DEF 也逐字节相同（第 45 条）。所以在同样的输入和同样的机器线程数下，这个流程是确定的。
    - 处理：新加 `flow/collect_run_logs.sh <tag>`，每次运行跑完生成 `logs/<tag>.tail.txt`（日志最后 60 行）和 `logs/<tag>.antenna.txt`（每个检查、修天线的步骤的两种计数和二极管数）。r2_c10、r4_c10 已补；之后的运行都带上。

49. **门级仿真：r4_c10 最终网表通过 A3、A4、A7、A10 前 100 块；N=3 综合网表通过 A1**
    - 用测试台自己的门级模式（`tb/Makefile` 的 `GLS=1`，Icarus 14 + sky130 功能模型），`scripts/run_gls.sh` 把 `tb/` 拷到容器的临时目录再跑，`tb/` 没动。日志在 `reports/gls/`。
    - 最终网表（`r4_c10/final/nl`，含时钟树、修时序缓冲器、二极管）：`TESTS=a03,a04,a07,a10 A10_BLOCKS=100`，4 个全过，仿真墙钟 3830 s。速度：先单跑 a03（659 拍、33.8 s，含启动），按约 19.5 拍/秒估 A7（约 13.2 万拍，含 K = 131073 的块）要 2 小时左右，没到 12 小时的报告线，就直接跑了。实际 A7 用了 776 s（13.2 万拍，约 170 拍/秒，a03 的估法把启动时间算进去了），A10 2900 s。
    - A1（N = 3）：用和 r4_c10 相同的综合设置（AREA 3、分模块综合、deferred_flatten），只多 `SLANG_ARGUMENTS` 里的 `-G N=3`，LibreLane 只跑到 `Yosys.Synthesis`（`flow/config_syn_n3.json`，970 个触发器）。A1 通过。这是综合网表，不是布局布线后的网表。
    - 反例：把最终网表里 PE (3,4) 的一个 acc 输入门 `a31oi_1` 换成 `o31ai_1`（`formal/mutate_netlist.py`），a03 在第 32 拍报错，错的正好是第 3 行第 4 列（`reports/gls/mut1_final_a03.log`）。

50. **形式等价：方法和进度**
    - 规格写的是先对 8×8 试 `sat -tempinduct`。我用的是按名字配对寄存器、再做归纳证明的方法：网表里每个寄存器位都是一根单独命名的线（如 `acc[13]`），把 RTL 的向量也按位拆开（`splitnets`），就能一一配对，然后证明每个配对点在“上一拍所有配对点相等”的前提下这一拍也相等。这样证出来的是两边从任何一致的状态出发都相同，比只从复位出发的 `sat -tempinduct` 强，而且不需要为不复位的 `sh`、数据寄存器另写约束。两种工具：
      - EQY（YosysHQ 的等价检查器，LibreLane 实验性的 `Yosys.EQY` 步骤用的就是它，`formal/eqy_run.sh`）：N = 2 综合网表 352 个分区全部证明等价，65 s。8×8 不行：中间的分区文件写到 14 GB 还没写完，会把磁盘占满，我停掉删了。
      - Yosys 内建的 `equiv_make / equiv_simple / equiv_induct`（`formal/lec_equiv.sh`，读法和准备与 EQY 相同，不写中间文件）：N = 2 综合网表 493 个配对点全部证明，8 分钟；8×8 综合网表 7272 个配对点，正在跑。
    - 踩到的坑：网表的寄存器名是按位的转义名，RTL 是向量，不拆开时只配上了 327 个点（主要是端口），归纳证明证不出来；`skew_dly` 用的二维寄存器数组要先 `memory` 展开，否则 EQY 的 PDR 不认。
    - 反例：N = 2 综合网表里 PE (1,0) 的 acc 输入门 `a31oi_1` 换成 `o31ai_1`。`lec_equiv.sh` 报 1 个配对点证不过（492 / 493），EQY 报 1 个分区证不过（`pe_array.g_row.1.g_col.0.u_pe.acc.0`），都正好指向改错的地方。

51. **a3_c9（AREA 3、9 ns，只记录）：没签核**
    - setup 9 个 corner 都为正，最差 max_ss +0.467 ns，是 rst_n 到 acc 的同步复位；寄存器到寄存器 +0.643。hold 最差 +0.062（min_ff）。DRC、LVS 0，cap 0。
    - 不通过：max slew 在三个 ss corner 各 2 条，是同一根网（PE (4,1) 内 `_0865_/Y` 到 `_0866_/B`，max_ss 0.893 ns，上限 0.75）；天线 1 条（PE (2,6) 一个触发器 D 端的 met1，超限 1.15 倍）。退出码 2。
    - 按 v0.8 只记录，不重跑。外推 fmax（max_ss，只作参考）117.2 MHz。

## 对照参考仓库 PITFALLS.md 第 0 节

参考仓库 `zlmy-kyz/sky130-backend-flow` 只读，没有运行里面的脚本。工艺和标准单元库相同（sky130A、sky130_fd_sc_hd）；工具版本不同（LibreLane 3.1.0.dev3 对 dev8，镜像 2026.10 对 2026.12，OpenROAD 26Q4-407 对 26Q4-3689，Yosys 0.70 对 0.71），所以数值只参考，变量和默认值都在 dev8 的源码里重新核对过。

| # | 清单项 | 对我们 | 依据 |
| --- | --- | --- | --- |
| 1 | 宏 LEF 的 ANTENNAGATEAREA；二极管 LEF 的栅面积 | 宏：不适用（v0 没有宏）。二极管：首点**踩到了**（漏报 8～10 条），第 1 轮起已避开 | 第 25、27 条 |
| 2 | MAX_SLEW / MAX_CAP_VIOLATION_CORNERS 设成 `*` | **已避开** | dev8 默认仍是 `[""]`；标定组按规格设了 `*`，退出码 2 就是它报的；默认、调参两组没设，但签核脚本按 9 个 corner 自己数，缺失也判不通过 |
| 3 | 用 SPEF 标定 LAYERS_RC | 标定组**已避开**；默认、调参两组**踩到了** | 标定组用规格表的值，拟合核对差 3% 以内；另两组用默认 met2 值，slew 违例 3415 / 328 条（第 26 条） |
| 4 | 宏 liberty 的 corner、max_transition、出数据的沿 | 不适用 | v0 没有 SRAM 宏；下一步做片上 buffer 时适用 |
| 5 | 先用“1 个宏 + 几十个寄存器”的小设计跑通 | 宏：不适用。思路**适用**：这次管脚文件的错误（第 19 条）和芯片太小（第 20 条）都是跑了全流程才发现 | 建议以后先用 N = 2 的阵列试配置，几分钟一轮 |
| 6 | 设 OPENROAD_THREADS | 不适用 | dev8 不设时默认等于机器线程数（`steps/openroad.py`），日志里每个 OpenROAD 进程都是 `-threads 4` |
| 7 | 打开 RUN_POST_GRT_DESIGN_REPAIR、RUN_POST_GRT_RESIZER_TIMING | 标定组**已避开**；调参组只开了后者；默认组**踩到了** | 见 resolved.json |
| 8 | 每项签核检查配一个反例 | 部分做了 | 签核脚本的退出码缺失已用反例验证（第 17 条）；slew、cap、天线计数还没有反例；天线有第 25 条的风险 |
| 9 | 综合网表存下来，签核认这一份 | **已避开** | 三组的综合网表、最终网表和标定组的 GDS、DEF 存在 `/mnt/project-files/npu-array-v0/runs_saved/` |

第 0 节以外对上的几条：A3（加法器被换成逐位进位）在整体展平综合时出现过，分模块综合后没有（第 14 条）；A8（用原始综合网表判断最慢路径会误判）和第 13 条是同一件事；B6（输入口 hold）对应第 22 条，但我们出现在 ss；B11 的“直接用 LibreLane 跑到 CTS 后比较”以后缩短扫描时可以用。标了 NPU 的几条（MAC 阵列成为全局最长路径、SRAM 读数据线）里，前一条和第 14 条一致，后一条要等加 SRAM 才能验证。

## 决策汇总（云端）

| 问题 | 决定 | 理由 |
| --- | --- | --- |
| 筛选时按什么排序 | 插缓冲后寄存器到寄存器的乘法级、累加级最差余量（ss） | LibreLane 的原始 WNS 被布局时一定会修的大扇出网络主导（第 13 条） |
| 布局前用哪些 corner | nom_tt / nom_ss / nom_ff | 布局前没有寄生参数，min / nom / max 只差 tech LEF，STA 结果相同 |
| 综合方式 | 建议分模块综合再展平，待用户确认 | 布局前余量多约 2.7 ns，面积 +7%（第 14 条） |
| 第 3 种策略 | DELAY 1（分模块）；若整体展平则 DELAY 3 | 按上面的排序第三好 |
| 三组共用的设置（规格表以外） | PL_TARGET_DENSITY_PCT 65，管脚按 pin_order.cfg | 布局密度要高于约 0.60 的初始利用率；管脚位置按规格“输入在左边和上边，输出在下边” |
| 标定组芯片放大几档 | 两档，955 µm（一档 = 边长 +5%） | 865 µm 布不下（第 20 条），910 µm 按实测面积估算仍超 0.75 |
| 三组并行跑 | 是 | 先拿到用户要的对比结果；代价是每组耗时变长 |
| 芯片尺寸 | 综合面积 / 0.6 作核心面积，加 LibreLane 默认边距，正方形，取整到 5 µm | 规格“按综合面积和 60% 利用率算出正方形芯片” |
