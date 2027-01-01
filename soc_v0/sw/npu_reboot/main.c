// npu_reboot : a program that ends while the NPU works must not harm the next one. The board changes
// programs without a reset: sys_reboot() jumps to the boot program, which loads the next one. In
// the simulation the boot program is only a jump to _start (sim/tb.cpp), so this program is its own
// successor: what is in .data stays, and `life` counts. Not for the board.
//   life 0      ends in a trap: interrupt of the NPU on and pending, the second image under way
//   life 1      an old program that knows nothing of the NPU: irq_test of the SoC, not changed
//   life 2 ..   ends at many moments of an image
//   last life   returns from main() with the NPU at work
// sim/tb.cpp looks whenever the boot program starts: the NPU must be at rest.
#include "testing.h"
#define main old_main
#define work old_work
#include "../irq_test/main.c"                             // brings trap_handler(): unknown cause -> sys_reboot()
#undef main
#undef work
#define STAYS __attribute__((section(".data"), aligned(8)))
#define ENDS 24
static int life STAYS = 0;
static npu_image_t in[2] STAYS = {0};
static npu_result_t out[2] STAYS = {0};

static int start(void) {                                  // two images, interrupt on
  for (int i = 0; i < 2; i++) npu_image(npu_photos[i], &in[i]);
  if (npu_init(npu_weights)) return 1;
  NPU_CTRL = NPU_RUN | NPU_IRQ_ON;
  return npu_start(&in[0], &out[0]) || npu_start(&in[1], &out[1]);
}
int main(void) {
  int n = life++;
  if (n == 0) {
    if (start() || npu_wait() < 0) return 1;
    printf_("\ninterrupt %s, the second image %s; the program ends in a trap\n", csr_read(mip) >> 11 & 1 ? "pending" : "MISSING", NPU_STATUS & NPU_BUSY ? "under way" : "MISSING");
    __asm__ volatile(".word 0");
  }
  if (n == 1) {
    for (int i = 0; i < 40; i++) ((uint32_t *)out)[i] = 0xA5A50000u + i;        // the next program is loaded here
    puts_("next program: irq_test");
    int bad = old_main();                                 // takes longer than two images
    for (int i = 0; i < 40; i++) bad |= ((uint32_t *)out)[i] != 0xA5A50000u + i ? 2 : 0;
    printf_("irq_test: %s, its memory: %s\n", bad & 1 ? "WRONG" : "ok", bad & 2 ? "WRONG, written by the NPU" : "ok");
    if (bad) return 1;
  }
  if (start()) { puts_("the NPU does not start: WRONG\n"); return 1; }
  if (n <= ENDS) {                                        // weights are loaded, one burst after the other
    for (uint32_t t = csr_read(mcycle), d = 1000 + 37 * n; csr_read(mcycle) - t < d;) ;
    sys_reboot();
  }
  printf_("ended %d times with the NPU at work\n", n);
  return 0;
}
