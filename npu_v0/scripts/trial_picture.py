"""Picture of one placement of npu_top: every cell coloured by its block, the macros with the edge
their pins are on, the I/O pins. usage (container): trial_picture.py <odb> <out.png> [title]"""
import os, re, subprocess, sys, tempfile
from PIL import Image, ImageDraw, ImageFont
odb, out = sys.argv[1:3]; title = sys.argv[3] if len(sys.argv) > 3 else ""
TCL = """read_db %s
set b [ord::get_db_block]; set d [$b getDieArea]; set c [$b getCoreArea]
foreach {k r} [list DIE $d CORE $c] { puts "$k [$r xMin] [$r yMin] [$r xMax] [$r yMax]" }
foreach i [$b getInsts] { set r [$i getBBox]; set m [$i getMaster]; puts "I [expr {[$m isBlock] ? "MACRO" : [$m getName]}] [$r xMin] [$r yMin] [$r xMax] [$r yMax] [$i getOrient] [$i getName]" }
foreach t [$b getBTerms] { if {[$t getSigType] in {POWER GROUND}} { continue }; set r [$t getBBox]; puts "P [$r xMin] [$r yMin] [$r xMax] [$r yMax] [$t getName]" }
exit
""" % odb
with tempfile.NamedTemporaryFile("w", suffix=".tcl", delete=False) as f: f.write(TCL)
t = subprocess.run(["/foss/tools/openroad-librelane/bin/openroad", "-exit", "-no_init", f.name], capture_output=True, text=True, check=True).stdout; os.unlink(f.name)
COL = {"u_array": ("array", (66, 133, 200)), "u_pp": ("post-processing", (225, 120, 50)), "u_buf": ("buffer (a_q, w_q, window)", (60, 160, 90)),
       "u_ctrl": ("controller", (150, 90, 180)), "u_dma": ("DMA", (200, 60, 100)), "u_regs": ("registers", (120, 90, 60)), "": ("repair and clock buffers, tie cells", (150, 150, 150))}
W = 1500; M = 40; L = 330
die = [int(x) for x in re.search(r"^DIE (.*)", t, re.M).group(1).split()]; core = [int(x) for x in re.search(r"^CORE (.*)", t, re.M).group(1).split()]
s = W / die[2]; X = lambda x: M + x * s; Y = lambda y: M + W - y * s
im = Image.new("RGB", (W + 2 * M + L, W + 2 * M), "white"); D = ImageDraw.Draw(im)
def font(n):
    try: return ImageFont.truetype("DejaVuSans.ttf", n)
    except OSError: return ImageFont.load_default(n)
box = lambda r, **k: D.rectangle([X(r[0]), Y(r[3]), X(r[2]), Y(r[1])], **k)
box(die, outline="black", width=2); box(core, outline=(190, 190, 190))
mac = []
for l in t.splitlines():
    if not l.startswith("I "): continue
    _, m, *r, o, n = l.split(maxsplit=7); r = [int(x) for x in r]
    if m == "MACRO": mac.append((r, o, n)); continue
    if m.startswith(("WELLTAP", "FILL", "DECAP")): continue
    b = re.match(r"(u_\w+)\.", n); box(r, fill=COL.get(b.group(1) if b else "", COL[""])[1])
for r, o, n in mac:
    box(r, fill=(238, 238, 238), outline="black", width=2)
    e = {"R0": "b", "MY": "b", "MX": "t", "R180": "t", "R90": "r", "MXR90": "r", "R270": "l", "MYR90": "l"}[o]
    q = {"b": (r[0], r[1], r[2], r[1]), "t": (r[0], r[3], r[2], r[3]), "l": (r[0], r[1], r[0], r[3]), "r": (r[2], r[1], r[2], r[3])}[e]
    D.line([X(q[0]), Y(q[1]), X(q[2]), Y(q[3])], fill=(210, 30, 30), width=6)
    k = re.search(r"g_(act|wgt)\\?\[(\d)", n); D.text(((X(r[0]) + X(r[2])) / 2, (Y(r[1]) + Y(r[3])) / 2), f"SRAM {k.group(1)} {k.group(2)}\n{o}", fill="black", font=font(24), anchor="mm", align="center")
for l in t.splitlines():
    if l.startswith("P "): r = [int(x) for x in l.split()[1:5]]; D.rectangle([X(r[0]) - 3, Y(r[3]) - 1, X(r[2]) + 3, Y(r[1]) + 1], fill="black")
x, y = W + 2 * M, M; D.text((x, y), title, fill="black", font=font(24)); y += 50
D.text((x, y), f"die {die[2] / 1000:.0f} x {die[3] / 1000:.0f} um", fill="black", font=font(18)); y += 40
for n, c in COL.values(): D.rectangle([x, y, x + 20, y + 20], fill=c); D.text((x + 28, y), n, fill="black", font=font(15)); y += 32
D.line([x, y + 10, x + 20, y + 10], fill=(210, 30, 30), width=6); D.text((x + 28, y), "macro edge with the pins", fill="black", font=font(15)); y += 32
D.rectangle([x, y + 7, x + 20, y + 11], fill="black"); D.text((x + 28, y), "I/O pins", fill="black", font=font(15))
im.save(out); print(out, im.size, len(mac), "macros")
