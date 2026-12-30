"""Stand-in for the pynq package, so that board/npu.py drives the simulated RTL.
Buffers behave like cached memory of the ARM: what is written stays in the numpy array
until sync_to_device(), what the NPU writes is seen only after sync_from_device().
test_board.py puts the simulation into `sim`."""
import numpy as np

sim = None                      # read(address), write(address, value), mem_write(word, array), mem_read(word, n)
next_free = [0x10000]           # byte address


class PynqBuffer(np.ndarray):
    def sync_to_device(self):
        sim.mem_write(self.physical_address // 8, np.asarray(self).reshape(-1).view("<u8"))

    def sync_from_device(self):
        np.asarray(self).reshape(-1).view("<u8")[:] = sim.mem_read(self.physical_address // 8, self.size)


def allocate(shape, dtype=np.uint32, **kw):
    b = np.random.default_rng(1).integers(0, 1 << 32, shape).astype(dtype).view(PynqBuffer)     # not cleared
    b.physical_address = next_free[0]
    next_free[0] += (b.nbytes + 4095) // 4096 * 4096
    return b


class MMIO:
    def __init__(self, base_addr, length=4):
        self.base, self.length = base_addr, length

    def read(self, offset=0):
        assert 0 <= offset < self.length and offset % 4 == 0
        return sim.read(self.base + offset)

    def write(self, offset, data):
        assert 0 <= offset < self.length and offset % 4 == 0
        sim.write(self.base + offset, int(data))


class Clocks:
    fclk0_mhz = 100.0


class Overlay:
    def __init__(self, bitfile_name, download=True):
        self.bitfile_name = bitfile_name
