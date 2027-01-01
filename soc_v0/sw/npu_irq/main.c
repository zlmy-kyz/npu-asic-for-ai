// npu_irq : interrupts of NPU, UART and timer together. The PC sends BYTES bytes, byte i is
// (i * 7 + 3) & 255; none may be lost while the NPU works. They come from the start, and the
// UART keeps 512, so that is first. Then: with its interrupt off, which it is after
// npu_init(), the NPU must not disturb anybody.
#include "testing.h"
#define BYTES 3000
#define IMAGES 5                                          // at least; on, as long as bytes come (32 ms on the board)
static npu_image_t in[4];
static npu_result_t out[2];
static volatile uint32_t n_npu, n_uart, n_timer, n_none, both, got, wrong_bytes, done, bad;
static uint32_t queued;

uint32_t trap_handler(uint32_t cause, uint32_t epc, uint32_t tval) {
  if (cause == 0x80000007u) { n_timer++; CLINT_MTIMECMPL = CLINT_MTIMEL + 400; return epc; }
  if (cause != 0x8000000Bu) { printf_("trap %x at %x (%x)\n", cause, epc, tval); sys_reboot(); }
  int any = 0;                                            // one line for both: always look at both
  if (NPU_IRQ & NPU_DONE) {
    any |= 1; n_npu++;
    NPU_IRQ = NPU_DONE;
    while ((NPU_STATUS >> 16) != (done & 0xFFFF)) {
      if (npu_wait() < 0 || wrong(&out[done % 2], done % 4)) bad++;
      done++;
      if (queued < IMAGES || got < BYTES) { if (npu_start(&in[queued % 4], &out[queued % 2])) bad++; queued++; }
    }
  }
  for (uint32_t d; !((d = UART_DATA) >> 31); got++) { any |= 2; if (d != ((got * 7 + 3) & 255)) wrong_bytes++; }
  n_uart += any >> 1; both += any == 3; n_none += any == 0;
  return epc;
}
int main(void) {
  uint32_t ref = work(7), rounds = 0, diff = 0;
  for (int i = 0; i < 4; i++) npu_image(npu_photos[i], &in[i]);
  if (npu_init(npu_weights)) bad++;
  NPU_CTRL = NPU_RUN | NPU_IRQ_ON;
  for (; queued < 2; queued++) if (npu_start(&in[queued], &out[queued])) bad++;
  UART_IE = 1;
  CLINT_MTIMECMPH = 0; CLINT_MTIMECMPL = CLINT_MTIMEL + 400;
  csr_set(mie, 0x880); csr_set(mstatus, 8);
  puts_("go\n");
  for (uint32_t t = csr_read(mcycle); (done < IMAGES || done != queued || got < BYTES) && csr_read(mcycle) - t < 10000000; rounds++) diff += work(7) != ref;
  csr_clear(mstatus, 8);
  uint32_t before = n_npu + n_uart + n_none;
  // interrupt of the NPU off: an image, and the CPU must not notice
  if (npu_init(npu_weights)) bad++;
  csr_set(mstatus, 8);
  if (npu_start(&in[0], &out[0]) || npu_wait() < 0 || wrong(&out[0], 0)) bad++;
  csr_clear(mstatus, 8);
  uint32_t quiet = n_npu + n_uart + n_none == before && (NPU_IRQ & NPU_DONE);
  printf_("\ninterrupt of the NPU off: %s\n", quiet ? "ok" : "WRONG");
  printf_("interrupts: NPU %u, UART %u (both at once %u), timer %u, without a reason %u\n", n_npu, n_uart, both, n_timer, n_none);
  printf_("images %u, wrong %u; bytes %u, wrong %u, overflow %u; rounds %u, different %u\n", done, bad, got, wrong_bytes, UART_STATUS >> 3 & 1, rounds, diff);
  int ok = quiet && done >= IMAGES && done == queued && !bad && got == BYTES && !wrong_bytes && !(UART_STATUS & 8) && !diff && n_timer > 5 && n_npu && n_uart;
  puts_(ok ? "PASS\n" : "FAIL\n");
  return !ok;
}
