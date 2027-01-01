// behind.c : linked to a program of the SoC that knows nothing of the NPU (--wrap=main). The NPU
// runs one image after the other behind it, kept going by its interrupt, and every result is
// checked. The program must still do the same, and the NPU as well.
#include "testing.h"
#define PHOTOS 4
int __real_main(void);
static npu_image_t in[PHOTOS];
static npu_result_t out[2];
static volatile uint32_t done, bad, stop;
static uint32_t queued;

static void queue(void) { if (npu_start(&in[queued % PHOTOS], &out[queued % 2])) bad++; else queued++; }

uint32_t trap_handler(uint32_t cause, uint32_t epc, uint32_t tval) {
  if (cause != 0x8000000Bu) { printf_("\n[trap] %x at %x (%x)\n", cause, epc, tval); sys_reboot(); }
  NPU_IRQ = NPU_DONE;                                     // first: an image that ends from now on comes again
  while ((NPU_STATUS >> 16) != (done & 0xFFFF)) {
    if (npu_wait() < 0 || wrong(&out[done % 2], done % PHOTOS)) bad++;
    done++;
    if (!stop) queue();
  }
  if (npu_error()) { bad++; NPU_CTRL = NPU_RUN; }          // no more interrupts
  return epc;
}

int __wrap_main(void) {
  for (int i = 0; i < PHOTOS; i++) npu_image(npu_photos[i], &in[i]);
  if (npu_init(npu_weights)) return 2;
  NPU_CTRL = NPU_RUN | NPU_IRQ_ON;
  queue(); queue();
  csr_set(mie, 0x800); csr_set(mstatus, 8);
  int r = __real_main();
  stop = 1;
  for (uint32_t t = csr_read(mcycle); done != queued && !bad && csr_read(mcycle) - t < 1000000;) ;
  csr_clear(mstatus, 8);
  if (done != queued) bad++;
  printf_("\n[npu behind it: %u images, %u wrong]\n", done, bad);
  return r | (bad != 0) | (done < 2) << 1;
}
