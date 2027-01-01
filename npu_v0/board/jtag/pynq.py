"""Stand-in for the pynq package: npu.py and selftest.py run unchanged on the PC and reach
the PYNQ-Z2 over JTAG (server.tcl). No SD card, no Linux on the board, no password.

    set PYTHONPATH to this folder, then    python selftest.py

The buffers are in the on-chip memory of the ARM, 192 KB at address 0, because the DDR is not
set up without an operating system. The NPU reads and writes it through the same HP port.
Like cached memory, a buffer reaches the board only with sync_to_device() and is read back
only with sync_from_device().
Environment: XSDB = path of xsdb.bat, or the default below. JTAG_TMP = folder for temporary
files, npu_v0/build by default.
"""
import atexit
import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np

XSDB = os.environ.get("XSDB", "D:/Xilinx/Vivado/2019.2/bin/xsdb.bat")
OCM = 0x30000                               # bytes
next_free = [0]


class _Board:
    def __init__(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        # not in the home folder: its name may have characters that Tcl or xsdb.bat stumble over
        tmp = Path(os.environ.get("JTAG_TMP") or Path(__file__).resolve().parents[2] / "build")
        tmp.mkdir(parents=True, exist_ok=True)
        self.dir = tempfile.TemporaryDirectory(dir=tmp, ignore_cleanup_errors=True)
        self.tmp = (Path(self.dir.name) / "words.bin").as_posix()
        self.log = open(Path(self.dir.name) / "xsdb.log", "w")
        script = (Path(__file__).resolve().parent / "server.tcl").as_posix()
        self.proc = subprocess.Popen([XSDB, script, str(port)], stdout=self.log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        end = time.time() + 30
        # connect only once it listens: an attempt that is given up looks like the end of the session
        while "READY" not in Path(self.log.name).read_text(errors="replace"):
            if time.time() > end or self.proc.poll() is not None:
                raise RuntimeError("no connection to the board:\n" + Path(self.log.name).read_text(errors="replace")[-1500:])
            time.sleep(0.2)
        self.sock = socket.create_connection(("127.0.0.1", port), 10)
        self.sock.settimeout(60)
        self.file = self.sock.makefile("rw", newline="\n")
        atexit.register(self.close)

    def ask(self, *words):
        self.file.write(" ".join("{%s}" % w for w in words) + "\n")
        self.file.flush()
        kind, _, text = self.file.readline().strip().partition(" ")
        if kind != "ok":
            raise RuntimeError("JTAG: " + (text or "connection lost"))
        return text

    def close(self):
        try:
            self.file.write("quit\n")
            self.file.flush()
            self.proc.wait(10)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()
        self.log.close()
        self.dir.cleanup()


_board = None


def board():
    global _board
    if _board is None:
        _board = _Board()
    return _board


class PynqBuffer(np.ndarray):
    def sync_to_device(self):
        np.asarray(self).tofile(board().tmp)
        board().ask("load", board().tmp, self.physical_address, self.nbytes // 4)

    def sync_from_device(self):
        board().ask("save", board().tmp, self.physical_address, self.nbytes // 4)
        np.asarray(self).reshape(-1).view("<u4")[:] = np.fromfile(board().tmp, "<u4", self.nbytes // 4)


def allocate(shape, dtype=np.uint32, **kw):
    b = np.random.default_rng(1).integers(0, 1 << 32, shape).astype(dtype).view(PynqBuffer)     # not cleared
    b.physical_address = next_free[0]
    next_free[0] += (b.nbytes + 127) // 128 * 128
    if next_free[0] > OCM:
        raise MemoryError("the on-chip memory is full")
    return b


class MMIO:
    def __init__(self, base_addr, length=4):
        self.base, self.length = base_addr, length

    def read(self, offset=0):
        assert 0 <= offset < self.length and offset % 4 == 0
        return int(board().ask("r", self.base + offset)) & 0xFFFFFFFF

    def write(self, offset, data):
        assert 0 <= offset < self.length and offset % 4 == 0
        board().ask("w", self.base + offset, int(data))


class Clocks:
    fclk0_mhz = 0.0                         # measured against the clock of the PC


class Overlay:
    def __init__(self, bitfile_name, download=True):
        self.bitfile_name = bitfile_name
        next_free[0] = 0
        if download:
            Clocks.fclk0_mhz = float(board().ask("start", Path(bitfile_name).resolve().as_posix()))
