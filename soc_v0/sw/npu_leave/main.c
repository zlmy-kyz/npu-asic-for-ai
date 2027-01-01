// npu_leave : ends with the interrupt of the NPU on and pending. For the board, and for the
// simulation of the whole board (tb/soc/board.py): the program after it must run as always.
// Gets a byte: 'T' ends in a trap, 'R' returns from main(). Needs no weights, so it is small;
// npu_reboot does the same with images under way, in the simulation.
#include "testing.h"
static uint64_t dump[4];

int main(void) {
  int how = uart_getc();
  NPU_CTRL = NPU_IRQ_ON;
  NPU_DUMP_SRC = 4u << 16; NPU_DUMP_DST = (uint32_t)dump;  // four words of the buffer, whatever they are
  for (uint32_t t = csr_read(mcycle); !(NPU_IRQ & NPU_DUMPED) && csr_read(mcycle) - t < 100000;) ;
  for (int i = 0; i < 20; i++) __asm__ volatile("nop");
  printf_("\ninterrupt of the NPU %s, the program %s\n", csr_read(mip) >> 11 & 1 ? "pending" : "MISSING", how == 'T' ? "ends in a trap" : "returns");
  if (how == 'T') __asm__ volatile(".word 0");
  return 0;
}
