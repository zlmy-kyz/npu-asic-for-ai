"""Print every table used in the buffer discussion (markdown, all estimates).

Usage: python estimate.py > 结果.md
"""
import sys
from math import ceil
from model import (N, PARAM_B, TAIL, autoencoder, ds_cnn, mobilenet_v1_025, resnet8,
                   resnet8_live, run_with_dma, weight_slices)

sys.stdout.reconfigure(encoding="utf-8", newline="\n")
MHZ = 100
IMG = 32 * 32 * 3

# IHP SG13G2 macros: width, height (um, LEF), KB, slow-corner clock-to-DOUT max (ns, liberty)
SRAM = {
    "512x64": (784.48, 191.34, 4, 6.73),
    "1024x64": (784.48, 336.46, 8, 7.58),
    "2048x64": (784.48, 626.70, 16, 9.29),
}
ARRAY_CELLS = 0.559          # mm2, array v1 step 1 (synthesis)
ARRAY_DIE = 1.082 ** 2       # mm2, planned die of array v1


def table(head, rows):
    print("| " + " | ".join(head) + " |")
    print("|" + " --- |" * len(head))
    for r in rows:
        print("| " + " | ".join(str(c) for c in r) + " |")
    print()


def c(n):
    return f"{n:,.0f}"


def mm2(name, count=1):
    w, h, _, _ = SRAM[name]
    return w * h * count / 1e6


def main():
    net = resnet8()
    live = resnet8_live()
    macs, weights = sum(l.macs for l in net), sum(l.weights for l in net)
    chans = sum(l.cout for l in net)
    # independent recount, written out by hand from the Keras source
    assert macs == (3*3*3*16 + 2*3*3*16*16) * 1024 + (3*3*16*32 + 3*3*32*32 + 16*32) * 256 \
        + (3*3*32*64 + 3*3*64*64 + 32*64) * 64 + 640 == 12_501_632
    assert weights == 77_360 and weights + chans == 77_706

    print("# ResNet-8 在 8×8 阵列上的估算\n")
    print("由 `estimate.py` 生成，按 100 MHz 算。这里的拍数、带宽都是按阵列规格的时序表推的估算，没有跑 RTL；SRAM 的尺寸和读数时间来自 PDK 的 LEF 和 liberty。\n")

    print("## 1. 网络\n")
    print(f"乘加 {c(macs)} 次；权重 {c(weights)} 个，偏置 {chans} 个，合计 {c(weights + chans)}\n")

    print("## 2. 切块和拍数（每拍读一个 64 位的激活字）\n")
    rows, tot = [], [0] * 6
    for l in net:
        useful = l.macs / 64
        full = l.blocks * l.k                      # cycles with in_valid = 1
        wait = l.cycles() - full                   # gaps and tail
        cyc = l.cycles()
        rows.append((l.name, f"{l.h}x{l.w}x{l.cin}", f"{l.kh}x{l.kw}/{l.stride}", l.cout, l.k,
                     f"{l.pix_groups} x {l.ch_groups}", l.blocks, l.interval(), c(cyc),
                     c(useful), c(full - useful), c((l.blocks - 1) * (l.interval() - l.k)), TAIL,
                     f"{useful / cyc:.1%}"))
        for i, v in enumerate((cyc, useful, full - useful,
                               (l.blocks - 1) * (l.interval() - l.k), TAIL, l.blocks)):
            tot[i] += v
        assert wait == (l.blocks - 1) * (l.interval() - l.k) + TAIL
    rows.append(("合计", "", "", "", "", "", tot[5], "", c(tot[0]), c(tot[1]), c(tot[2]),
                 c(tot[3]), tot[4], f"{tot[1] / tot[0]:.1%}"))
    table(["层", "输入", "核/步长", "输出通道", "K", "像素组 × 通道组", "块数", "每块拍数",
           "总拍数", "有效计算", "边角没填满", "块间等待", "最后读出", "利用率"], rows)
    base = tot[0]
    print(f"{base / MHZ / 1e3:.2f} ms 一张图，每秒 {MHZ * 1e6 / base:.0f} 张\n")
    two = sum(l.cycles(act_words=2) for l in net)
    print(f"如果每拍能读两个激活字：{c(two)} 拍（{two / base - 1:+.1%}）\n")

    print("## 3. 缓存需求（字节）和片外数据量\n")
    rows = []
    for l in net:
        par = l.cout * PARAM_B
        rows.append((l.name, c(l.in_b), c(l.out_b), c(l.out_b * 4), c(l.weights), par,
                     c(l.k * N + N * PARAM_B), c(sum(live[l.name])),
                     f"{(l.weights + par) / l.cycles():.2f}",
                     f"{(l.in_b + l.out_b + l.weights + par) / l.cycles():.2f}"))
    par = chans * PARAM_B
    rows.append(("合计或最大", "", "", "", c(weights), c(par),
                 c(max(b for b, _ in weight_slices(net))),
                 c(max(sum(v) for v in live.values())), "", ""))
    table(["层", "输入", "输出 INT8", "输出 INT32", "权重", "requant 参数",
           "一份权重（8 个输出通道，含参数）", "同时要留的激活", "只从片外送权重，字节/拍",
           "全部从片外搬，字节/拍"], rows)
    moved = sum(l.in_b + l.out_b for l in net)
    table(["片上留什么", "每张图从片外搬（字节）", "全速时 MB/s"],
          [(k, c(b), f"{b * MHZ * 1e6 / base / 1e6:.1f}") for k, b in (
              ("激活和全部权重", IMG + 10),
              ("只留激活", IMG + 10 + weights + par),
              ("都不留", moved + weights + par))])

    print("权重边算边送、两块轮换时，每张图的拍数：\n")
    table(["送数速度，字节/拍", "MB/s", "拍数", "慢多少"],
          [(r, f"{r * MHZ:.0f}", c(v), f"{v / base - 1:.1%}")
           for r in (0.125, 0.25, 0.5, 1, 2, 4, 8)
           for v in [run_with_dma(net, IMG + 10, r)]])

    print("## 4. SRAM 宏\n")
    rows = []
    for n, (w, h, kb, ns) in SRAM.items():
        rows.append((n, kb, f"{w * h / 1e6:.3f}", f"{w * h / 1e6 / kb:.4f}", ns,
                     f"{ns * 1.05:.2f}", f"{10 - 0.25 - ns * 1.05:.2f}"))
    table(["宏", "KB", "mm²", "mm²/KB", "慢条件读数 ns", "加 5% 降额", "10 ns 减 0.25 后还剩"], rows)
    slice_max = max(b for b, _ in weight_slices(net))
    all_w = ceil((weights + par) / 8192)
    opts = [
        ("小：权重边算边送", [("1024x64", 2)], [("1024x64", 4)]),
        ("小，换 4 KB 的宏", [("512x64", 4)], [("512x64", 8)]),
        ("大：权重全放片上", [("1024x64", all_w)], [("1024x64", 4)]),
    ]
    rows = []
    for name, wm, am in opts:
        kb = lambda ms: sum(SRAM[m][2] * k for m, k in ms)
        area = sum(mm2(m, k) for m, k in wm + am)
        rows.append((name, kb(wm), kb(am), sum(k for _, k in wm + am), f"{area:.2f}",
                     f"{area / ARRAY_DIE:.1f} 倍"))
    table(["方案", "权重 KB", "激活 KB", "宏个数", "SRAM mm²", "是阵列芯片 1.17 mm² 的"], rows)
    print(f"最大的一份权重 {slice_max} 字节 = {slice_max / 8:.0f} 个字；"
          f"全部权重和参数 {c(weights + par)} 字节，要 {all_w} 块 8 KB\n")

    print("## 5. 影子寄存器（双缓冲）\n")
    rows, a = [], 0
    for l in net:
        y, z = l.cycles(), l.cycles(shadow=False)
        a += z
        rows.append((l.name, l.k, c(y), c(z), f"{z / y - 1:+.0%}"))
    rows.append(("合计", "", c(base), c(a), f"{a / base - 1:+.1%}"))
    table(["层", "K", "有（拍）", "没有（拍）", "多多少"], rows)
    ff, mux = 22.5792, 12.7008                     # EZ130 DFFQX1, MUX2X1 (um2)
    lo = 64 * (34 * ff + 32 * mux) / 1e6           # one more mux than a bare shift path
    hi = 64 * (34 * ff + 32 * 2 * mux) / 1e6
    print(f"影子寄存器约 {lo:.3f}～{hi:.3f} mm²，占阵列综合面积的 {lo / ARRAY_CELLS:.0%}～"
          f"{hi / ARRAY_CELLS:.0%}（按触发器和选择器个数推，没有单独综合过）\n")

    print("## 6. 别的网络放在同一个阵列上\n")
    rows = []
    for name, n in (("ResNet-8，16 通道", net), ("ResNet-8，26 通道", resnet8(26)),
                    ("ResNet-8，32 通道", resnet8(32)),
                    ("MobileNetV1 0.25（有没有人）", mobilenet_v1_025()), ("DS-CNN（语音关键词）", ds_cnn()),
                    ("自编码器（异响检测）", autoencoder())):
        m, cy = sum(l.macs for l in n), sum(l.cycles() for l in n)
        dw = sum(l.cycles() for l in n if l.kind == "dw")
        dm = sum(l.macs for l in n if l.kind == "dw")
        rows.append((name, f"{m / 1e6:.2f} M", c(sum(l.weights for l in n)), c(cy),
                     f"{m / 64 / cy:.0%}", f"{dw / cy:.0%}" if dw else "-",
                     f"{dm / m:.0%}" if dw else "-"))
    table(["网络", "乘加", "权重", "拍数", "利用率", "逐通道卷积占拍数",
           "逐通道卷积占乘加"], rows)
    print(f"ResNet-8 26 通道：同时要留的激活 "
          f"{c(max(sum(v) for v in resnet8_live(26).values()))} 字节，最大 K "
          f"{max(l.k for l in resnet8(26))}\n")


if __name__ == "__main__":
    main()
