"""Zero-delay Verilog models of the cells of a netlist, from the functions in the Liberty file.

  gls_cells.py NETLIST LIBERTY OUT.v [FAULTS]   the netlist and behind it the cells it uses
  gls_cells.py --check NETLIST LIBERTY OUT.v    a testbench that compares these models with the
                                                Verilog models of the library, for every input

Cells without pins (fillers) are left out of the netlist: the time Verilator needs grows with
the square of the number of cells. Nothing else of the netlist is touched, except with FAULTS:
then so many gates, chosen at random, get a switch. In the simulation +fault=N inverts one
input of gate number N, as if it were wired wrongly; without it all gates are right.

Files may be gzipped. A cell that is neither in the library nor in PHYSICAL is an error, so
is a sequential cell with more than a clock and a next state (latch, asynchronous reset).
"""
import gzip
import random
import re
import sys

PHYSICAL = re.compile(r"(FILLER\d+|WELLTAP|DECAP\d+)$")       # no logic, no signal pins
MACROS = {"RM_IHPSG13_1P_1024x64_c2_bm_bist"}


def text(path):
    with (gzip.open if path.endswith(".gz") else open)(path, "rt", encoding="utf-8", errors="replace") as f:
        return f.read()


def block(t, at):
    """the text between the brace that opens at or after `at` and its partner"""
    i = t.index("{", at)
    depth, j = 1, i + 1
    for m in re.compile(r'"[^"]*"|[{}]').finditer(t, j):
        depth += {"{": 1, "}": -1}.get(m[0], 0)
        if depth == 0:
            return t[j:m.start()]
    sys.exit("Liberty: brace without a partner")


def groups(t, kind):
    for m in re.finditer(rf'(?<![\w"]){kind}\s*\(\s*([^)]*?)\s*\)\s*(?=\{{)', t):
        yield m[1].replace('"', ""), block(t, m.end())


def attribute(t, name):
    m = re.search(rf'(?<!\w){name}\s*:\s*"?([^";\n]*)"?\s*;', t)
    return m[1].strip() if m else None


def expression(f):
    """Liberty function -> Verilog: ! and ' invert, * & and a blank are AND, + | are OR, ^ is XOR"""
    tok = re.findall(r"[A-Za-z_]\w*|[01]|[()!'*&+|^]", f)
    if "".join(tok) != re.sub(r"\s", "", f):
        sys.exit(f"function not understood: {f}")
    pos = 0

    def peek():
        return tok[pos] if pos < len(tok) else None

    def next_():
        nonlocal pos
        pos += 1
        return tok[pos - 1]

    def atom():
        x = next_()
        if x == "!":
            return f"~{atom()}"
        if x == "(":
            x = f"({level_or()})"
            if next_() != ")":
                sys.exit(f"function not understood: {f}")
        elif x in "01":
            x = f"1'b{x}"
        elif not re.match(r"\w", x):
            sys.exit(f"function not understood: {f}")
        while peek() == "'":
            next_()
            x = f"(~{x})"
        return x

    def level_xor():
        x = atom()
        while peek() == "^":
            next_()
            x = f"({x} ^ {atom()})"
        return x

    def level_and():
        x = level_xor()
        while peek() is not None and peek() not in ("+", "|", ")"):
            if peek() in "*&":
                next_()
            x = f"({x} & {level_xor()})"
        return x

    def level_or():
        x = level_and()
        while peek() in ("+", "|"):
            next_()
            x = f"({x} | {level_and()})"
        return x

    out = level_or()
    if pos != len(tok):
        sys.exit(f"function not understood: {f}")
    return out


def cell(name, body):
    """inputs, {output: expression}, None or (clock, next state)"""
    ins, outs, state = [], {}, None
    for kind in ("latch", "statetable"):
        if any(True for _ in groups(body, kind)):
            sys.exit(f"{name}: {kind} in a netlist that must have none")
    regs = list(groups(body, "ff"))
    if regs:
        (names, ff), = regs
        if attribute(ff, "clear") or attribute(ff, "preset"):
            sys.exit(f"{name}: asynchronous reset in a netlist that must have none")
        q, qn = [x.strip() for x in names.split(",")]
        state = (expression(attribute(ff, "clocked_on")), expression(attribute(ff, "next_state")), q, qn)
    for pin, p in groups(body, "(?<!pg_)pin"):
        # attributes of the pin itself, not of the groups inside
        d, f = attribute(p, "direction"), attribute(p, "function")
        if d == "input":
            ins.append(pin)
        elif d == "output":
            if f is None:
                sys.exit(f"{name}: output {pin} without a function")
            outs[pin] = expression(f)
        else:
            sys.exit(f"{name}: pin {pin} has the direction {d}")
    return ins, outs, state


def verilog(name, ins, outs, state, prefix="", switch=False):
    if switch:                              # FAULT: its number, PIN: the input that is inverted
        s = f"module F_{name} #(parameter int FAULT = 0, PIN = 0) ({', '.join([f'output {o}' for o in outs] + [f'input {i}_' for i in ins])});\n"
        s += "".join(f"  wire {i} = {i}_ ^ (PIN == {k} && gls_pkg::fault == FAULT);\n" for k, i in enumerate(ins))
    else:
        s = f"module {prefix}{name} ({', '.join([f'output {o}' for o in outs] + [f'input {i}' for i in ins])});\n"
    if state:
        clock, nxt, q, qn = state
        s += f"  reg {q};\n  wire {qn} = ~{q};\n  always @(posedge {clock}) {q} <= {nxt};\n"
    return s + "".join(f"  assign {o} = {f};\n" for o, f in outs.items()) + "endmodule\n"


def check(cells):
    """plain Verilog for Icarus; the library has the real names, our models the prefix L_"""
    s = "`timescale 1ns/1ps\nmodule cell_check;\n  integer i, bad = 0, n = 0;\n"
    run = ""
    for k, (name, (ins, outs, state)) in enumerate(sorted(cells.items())):
        w = max(len(ins), 1)
        s += f"  reg [{w - 1}:0] i{k}; wire [{len(outs) - 1}:0] a{k}, b{k};\n"
        for p, o in (("", "a"), ("L_", "b")):
            pins = [f".{x}(i{k}[{j}])" for j, x in enumerate(ins)] + [f".{x}({o}{k}[{j}])" for j, x in enumerate(outs)]
            s += f"  {p}{name} {o}u{k} ({', '.join(pins)});\n"
        if state:
            c = ins.index(re.sub(r"\W", "", state[0]))
            # clock low, data, clock high (compare), data changes while high (compare), low (compare)
            run += (f"    for (i = 0; i < 64; i = i + 1) begin\n      i{k}[{c}] = 0; #5; i{k} = $random; i{k}[{c}] = 0; #5; i{k}[{c}] = 1; #5 look(\"{name}\", a{k} === b{k});\n"
                    f"      i{k} = ~i{k}; i{k}[{c}] = 1; #5 look(\"{name}\", a{k} === b{k}); i{k}[{c}] = 0; #5 look(\"{name}\", a{k} === b{k});\n    end\n")
        else:
            run += f"    for (i = 0; i < {1 << len(ins)}; i = i + 1) begin i{k} = i; #5 look(\"{name}\", a{k} === b{k}); end\n"
    return (s + "  task look(input [8*20:1] name, input same);\n    begin\n      n = n + 1;\n      if (!same) begin bad = bad + 1; if (bad <= 20) $display(\"%0s: differs, case %0d\", name, i); end\n    end\n  endtask\n"
            f"  initial begin\n{run}    $display(\"%s: {len(cells)} cells, %0d comparisons, %0d differences\", bad == 0 ? \"PASS\" : \"FAIL\", n, bad);\n    $finish;\n  end\nendmodule\n")


INSTANCE = re.compile(r"^(\s*)([A-Z][A-Za-z0-9_]*)(\s+(?:\\\S+\s|\w+\s*)\s*\()", re.M)


def with_faults(net, cells, count):
    """`count` gates become F_<cell>; not the clock: a flip-flop changes at its D only"""
    clock = {c: x[2][0] for c, x in cells.items() if x[2]}
    spots = [m for m in INSTANCE.finditer(net)
             if m[2] in cells and cells[m[2]][1] and cells[m[2]][0] and not re.match(r"\s+(clkbuf|delaybuf|clkload)", m[3])]
    rnd = random.Random(1)
    chosen = sorted(rnd.sample(spots, min(count, len(spots))), key=lambda m: m.start())
    out, at, used = [], 0, {}
    for n, m in enumerate(chosen, 1):
        ins = cells[m[2]][0]
        pin = rnd.choice([k for k, i in enumerate(ins) if i != clock.get(m[2])])
        pins = net.index(");", m.end())
        body = re.sub(r"\.(\w+)\s*\(", lambda p: f".{p[1]}_(" if p[1] in ins else p[0], net[m.end():pins])
        out += [net[at:m.start()], f"{m[1]}F_{m[2]} #({n}, {pin}){m[3]}", body]
        at = pins
        used[m[2]] = cells[m[2]]
        print(f"fault {n}: {m[2]} {ins[pin]} of {m[3].strip(' (').strip()}")
    return "".join(out) + net[at:], "".join(verilog(c, *x, switch=True) for c, x in sorted(used.items()))


def main():
    args = sys.argv[1:]
    checking = args[0] == "--check"
    netlist, liberty, out = args[checking:][:3]
    faults = int(args[3]) if not checking and len(args) > 3 else 0
    net = text(netlist)
    used = {m[2] for m in INSTANCE.finditer(net)} - MACROS
    lib = text(liberty)
    at = {m[1]: m.end() for m in re.finditer(r'(?<!\w)cell\s*\(\s*"?(\w+)"?\s*\)\s*(?=\{)', lib)}
    physical = {c for c in used if PHYSICAL.match(c)}
    missing = used - set(at) - physical
    if missing:
        sys.exit(f"cells without a model: {sorted(missing)}")
    cells = {c: cell(c, block(lib, at[c])) for c in sorted(used - physical)}
    with open(out, "w", newline="\n") as f:
        f.write(f"// made by gls_cells.py from {netlist.split('/')[-1]} and {liberty.split('/')[-1]}\n")
        if checking:
            cells = {c: x for c, x in cells.items() if x[1]}       # an antenna diode has no output
            f.write("\n".join(verilog(c, *x, prefix="L_") for c, x in cells.items()) + check(cells))
        else:
            total = {c: 0 for c in used | MACROS}
            for m in INSTANCE.finditer(net):
                if m[2] in total:
                    total[m[2]] += 1
            net, n = re.subn(r"^\s*(?:%s)\s+(?:\\\S+\s|\w+\s*)\s*\(\s*\);\n" % ("|".join(sorted(physical)) or "-"), "", net, flags=re.M)
            if n != sum(total[c] for c in physical):
                sys.exit("a cell without logic has pins")
            switches = ""
            if faults:
                net, switches = with_faults(net, cells, faults)
            f.write(net + "\n" + "\n".join(verilog(c, *x) for c, x in cells.items()) + switches)
            print(f"netlist: {sum(total.values()) - n} cells of {len(cells)} kinds, {sum(total[c] for c, x in cells.items() if x[2])} flip-flops, "
                  f"{sum(total[c] for c in MACROS)} SRAMs; {n} cells without logic left out")


if __name__ == "__main__":
    main()
