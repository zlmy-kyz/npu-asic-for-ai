// npu_stuck : for tb/soc/mutants.py, which breaks the NPU so that a clear never ends. Then
// npu_init() must give up, and the program must still get back to the boot program. Simulation
// only: the boot program is a jump to _start there, .data stays (see npu_reboot).
#include "testing.h"
#define STAYS __attribute__((section(".data")))
static int life STAYS = 0, e STAYS = 0;
static uint32_t t STAYS = 0;

int main(void) {
  if (life++ == 0) {
    npu_limit = 5000;
    puts_("\nnpu_init: "); uart_flush();
    t = csr_read(mcycle); e = npu_init((void *)0x80000000); t = csr_read(mcycle) - t;
    printf_("%d after %u cycles\nend of the program: ", e, t); uart_flush();
    t = csr_read(mcycle);
    sys_reboot();
  }
  t = csr_read(mcycle) - t;
  printf_("boot program after %u cycles\n", t);
  return e != NPU_TIMEOUT || t > 110000;
}
