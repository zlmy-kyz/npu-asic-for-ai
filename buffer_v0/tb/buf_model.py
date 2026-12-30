"""Model of the buffer, written from the spec (v0.2), not from the RTL.

process(t, ...) takes the requests of cycle t and enters what the outputs must
be in later cycles into `exp`. Memory words are 64-bit integers; None means
unknown (never written, or damaged by a broken rule), and an output that depends
on an unknown word is not compared.
"""
LAT = 3                       # request to output, every read port
BANK = 1024
M64 = (1 << 64) - 1
# it_al: first pixel, distance of the pixels (spec, section "alignment")
AL = {0: (23, 1), 1: (16, 1), 2: (9, 1), 3: (16, 2), 4: (9, 2), 5: (2, 2), 6: (24, 1)}
# flags of tb_buf.sv
OUT_V, H_RDY, H_RV, PR_RV, PAR_V, IN_V, IN_F, IN_L = (1 << i for i in range(7, -1, -1))


class BufModel:
    def __init__(self, wb):
        self.wb = wb
        self.act = [None] * (4 * BANK)
        self.wmem = [None] * (wb * BANK)
        self.exp = {}         # cycle -> [flags, in_a, in_b, pr_rdata, h_rdata]
        self.win = [None] * 4 # newest word last
        self.hold = None      # DMA request that is not done yet
        self.last_do = -10    # cycle in which the latest DMA request was done
        self.dma_reads = 0
        self.waits = 0        # cycles a DMA request had to wait for its bank

    def _exp(self, t):
        e = self.exp.get(t)
        if e is None:
            e = self.exp[t] = [0, None, None, None, None]
        return e

    def reset(self):
        """A reset cycle: requests are ignored, everything in flight is dropped.
        The SRAM keeps its content."""
        self.exp.clear()
        self.win = [None] * 4
        self.hold = None

    def aligned(self, al):
        """The 8 pixels as one integer, or None if one of them is unknown."""
        off, step = AL[al]
        first, last = off // 8, (off + 7 * step) // 8
        words = self.win[first:last + 1]
        if None in words:
            return None
        v = 0
        for i, w in enumerate(words):
            v |= w << (64 * i)
        v >>= 8 * (off - 8 * first)
        if step == 1:
            return v & M64
        return int.from_bytes(v.to_bytes(32, "little")[0:16:2], "little")

    def process(self, t, ar, it, pr, pw, h, pad):
        """ar (pad, addr) | it (par, addr, al, first, last) | pr addr |
        pw (addr, data) | h (we, sel, addr, data); None = no request."""
        use = []              # activation banks used by ar, pr, pw
        if it is not None:
            par, addr, al, first, last = it
            e = self._exp(t + LAT)
            e[1] = self.wmem[addr] if addr < len(self.wmem) else None
            if par:
                e[0] |= PAR_V
            else:
                e[0] |= IN_V | (IN_F if first else 0) | (IN_L if last else 0)
                e[2] = self.aligned(al)
        ar_word = None
        if ar is not None:
            if ar[0]:
                ar_word = pad * 0x0101010101010101
            else:
                ar_word = self.act[ar[1]]
                use.append(ar[1] // BANK)
        if pr is not None:
            use.append(pr // BANK)
            e = self._exp(t + LAT)
            e[0] |= PR_RV
            e[3] = self.act[pr]
        if pw is not None:
            use.append(pw[0] // BANK)
            self.act[pw[0]] = pw[1]
        if len(use) > 1 and len(set(use)) < len(use):   # rule 1 is broken: data undefined
            if pw is not None:
                self.act[pw[0]] = None
            if pr is not None:
                e[3] = None
            if ar is not None and not ar[0]:
                ar_word = None
        if ar is not None:
            self.win = self.win[1:] + [ar_word]
        # DMA: a request taken in cycle t is done in the first later cycle in
        # which nobody else uses its bank
        q = self.hold
        if q is not None:
            we, sel, addr, data = q
            if sel:
                addr %= BANK * (1 << (self.wb - 1).bit_length())
                busy = it is not None and it[1] // BANK == addr // BANK
                mem = self.wmem
            else:
                addr %= 4 * BANK
                busy = addr // BANK in use
                mem = self.act
            if busy:
                self.waits += 1
            else:
                self.hold = None
                self.last_do = t
                if we:
                    if addr < len(mem):
                        mem[addr] = data
                else:
                    self.dma_reads += 1
                    e = self._exp(t + LAT)
                    e[0] |= H_RV
                    e[4] = mem[addr] if addr < len(mem) else None
        elif h is not None:
            self.hold = h
