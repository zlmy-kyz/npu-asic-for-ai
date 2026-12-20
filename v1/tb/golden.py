"""Bit-exact golden model of the PE (spec v1: 2-stage, default) and of the
measurement wrapper. pipe=1 keeps the v0 behaviour for reference.

State is None where the RTL register is X (never written).
"""

AW = 32
MASK = (1 << AW) - 1


def wrap32(x):
    x &= MASK
    return x - (1 << AW) if x & (1 << (AW - 1)) else x


class PEModel:
    """reset_mode: 'ctrl' (only en_out/clr_out), 'acc' (+acc, spec v1
    choice), 'all' (every register). pipe: 2 (spec v1: prod_q register,
    stage 2 controlled by en_out/clr_out, i.e. en/clr one cycle late) or
    1 (spec v0)."""

    def __init__(self, reset_mode="acc", pipe=2):
        self.reset_mode = reset_mode
        self.pipe = pipe
        self.s1 = None  # pipe=2 stage-1 state: (en_d, clr_d, prod_q)
        self.a_out = None
        self.b_out = None
        self.en_out = None
        self.clr_out = None
        self.acc = None

    def step(self, rst_n, a, b, en, clr):
        """Advance one rising edge with the given input values."""
        if self.pipe == 1:
            src = (en, clr, a * b)
        else:
            # stage 2 uses (en_out, clr_out, prod_q) = last cycle's inputs;
            # en_out/clr_out are reset, prod_q is not (except 'all')
            src = self.s1
            self.s1 = (en if rst_n else 0, clr if rst_n else 0,
                       0 if (not rst_n and self.reset_mode == "all") else a * b)
        if not rst_n and self.reset_mode in ("acc", "all"):
            self.acc = 0
        elif src is not None and src[0]:
            if src[1]:
                self.acc = wrap32(src[2])
            else:
                self.acc = None if self.acc is None else wrap32(self.acc + src[2])
        if not rst_n and self.reset_mode == "all":
            self.a_out = self.b_out = 0
        else:
            self.a_out = a
            self.b_out = b
        if not rst_n:
            self.en_out = 0
            self.clr_out = 0
        else:
            self.en_out = en
            self.clr_out = clr


class MergeStage:
    """Optional carry-save variant (rtl_var/csa): the visible acc is a
    register that merges the internal sum/carry pair every cycle, so it shows
    the internal accumulator value one cycle late (0 while in reset)."""

    def __init__(self, inner):
        self.inner = inner
        self.acc = None

    def step(self, rst_n, a, b, en, clr):
        prev = self.inner.acc
        self.inner.step(rst_n, a, b, en, clr)
        self.acc = 0 if not rst_n else prev

    def __getattr__(self, name):
        return getattr(self.inner, name)


def make_pe(csa=False, **kw):
    return MergeStage(PEModel(**kw)) if csa else PEModel(**kw)


class WrapModel:
    """pe_wrap: one register stage on a/b/en/clr in front of the PE.

    en_q/clr_q are reset like the PE's en_out/clr_out; a_q/b_q are not.
    """

    def __init__(self, **kw):
        self.pe = make_pe(**kw)
        self.q = None  # (a, b, en, clr) held in input regs; None = X

    def step(self, rst_n, a, b, en, clr):
        if self.q is not None:
            self.pe.step(rst_n, *self.q)
        elif not rst_n:
            # input regs still X: only the PE's reset registers become known
            core = self.pe.inner if isinstance(self.pe, MergeStage) else self.pe
            core.en_out = 0
            core.clr_out = 0
            if core.reset_mode in ("acc", "all"):
                core.acc = 0
                self.pe.acc = 0
        self.q = (a, b, en, clr) if rst_n else (a, b, 0, 0)

    def __getattr__(self, name):
        return getattr(self.pe, name)
