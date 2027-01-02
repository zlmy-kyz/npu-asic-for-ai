// npu_irq : interrupts of NPU, UART and timer together. The PC sends BYTES bytes, byte i is
// (i * 7 + 3) & 255; none may be lost while the NPU works. They come from the start, and the
// UART keeps 512, so there is little time before that. First both are made to wait before the CPU may
// take an interrupt: one line for both, it must be on, and both must be found. At the end: with
// its interrupt off, which it is after npu_init(), the NPU must not disturb anybody.
// soc_v1: the one of soc_v0 wrote 0 into the upper half of mtimecmp. Once the board has been on for 2^32 ticks
// (277 s at 155 MHz, 429 s at 100) mtime is always larger, the timer interrupts without end and the program
// stands still.
#include "testing.h"
#define BYTES 3000
#define TOGETHER 10
#define IMAGES 5                                          // at least; on, as long as bytes come (32 ms on the board)
static npu_image_t in[4];
static npu_result_t out[2];
static uint64_t dump[2];
static volatile uint32_t n_npu, n_uart, n_timer, n_none, both, got, wrong_bytes, done, bad;
static uint32_t queued;

// the next interrupt of the timer, `ticks` from now, in 64 bits. First the largest value: nothing must fire in between
static void timer_in(uint32_t ticks) {
  uint32_t h, l;
  do { h = CLINT_MTIMEH; l = CLINT_MTIMEL; } while (h != CLINT_MTIMEH);
  uint64_t t = ((uint64_t)h << 32 | l) + ticks;
  CLINT_MTIMECMPH = ~0u; CLINT_MTIMECMPL = (uint32_t)t; CLINT_MTIMECMPH = (uint32_t)(t >> 32);
}
uint32_t trap_handler(uint32_t cause, uint32_t epc, uint32_t tval) {
  if (cause == 0x80000007u) { n_timer++; timer_in(400); return epc; }
  if (cause != 0x8000000Bu) { printf_("trap %x at %x (%x)\n", cause, epc, tval); sys_reboot(); }
  int any = 0;                                            // one line for both: always look at both
  if (NPU_IRQ & NPU_DUMPED) { any |= 1; n_npu++; NPU_IRQ = NPU_DUMPED; }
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
// A word moved out of the buffer is the quickest cause of the NPU (no weights needed), a byte that
// has come the one of the UART. Interrupts are not allowed until both are there. The line must be
// on with either of them and with both, and one interrupt must serve both. Returns what is wrong.
static uint32_t on[4], served;                            // enabled: nobody, NPU, UART, both
static uint32_t together(void) {
  csr_set(mie, 0x800);
  for (int i = 0; i < TOGETHER; i++) {
    NPU_DUMP_SRC = 1u << 16; NPU_DUMP_DST = (uint32_t)dump;
    for (uint32_t t = csr_read(mcycle); (!(NPU_IRQ & NPU_DUMPED) || UART_STATUS & 4) && csr_read(mcycle) - t < 100000000;) ;
    for (int e = 0; e < 4; e++) {
      NPU_CTRL = e & 1 ? NPU_IRQ_ON : 0; UART_IE = e >> 1;
      for (int k = 0; k < 20; k++) __asm__ volatile("nop");
      on[e] += csr_read(mip) >> 11 & 1;
    }
    uint32_t b = both, n = n_npu;
    csr_set(mstatus, 8);
    for (int k = 0; k < 50; k++) __asm__ volatile("nop");
    csr_clear(mstatus, 8);
    served += both == b + 1 && n_npu == n + 1;
  }
  return on[0] + 4 * TOGETHER - on[1] - on[2] - on[3] - served;
}
static void show(void) {
  printf_("\nboth pending, %d times: line on for nobody %u, NPU %u, UART %u, both %u; served together %u\n", TOGETHER, on[0], on[1], on[2], on[3], served);
}
int main(void) {
  for (int i = 0; i < 4; i++) npu_image(npu_photos[i], &in[i]);
  if (together()) { show(); puts_("FAIL\n"); return 1; }    // printed later if it is right: bytes are coming
  uint32_t ref = work(7), rounds = 0, diff = 0;           // takes as long as 450 bytes
  if (npu_init(npu_weights)) bad++;
  NPU_CTRL = NPU_RUN | NPU_IRQ_ON;
  for (; queued < 2; queued++) if (npu_start(&in[queued], &out[queued])) bad++;
  UART_IE = 1;
  timer_in(400);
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
  show();
  printf_("interrupt of the NPU off: %s\n", quiet ? "ok" : "WRONG");
  printf_("interrupts: NPU %u, UART %u (both at once %u), timer %u, without a reason %u\n", n_npu, n_uart, both, n_timer, n_none);
  printf_("images %u, wrong %u; bytes %u, wrong %u, overflow %u; rounds %u, different %u\n", done, bad, got, wrong_bytes, UART_STATUS >> 3 & 1, rounds, diff);
  int ok = quiet && done >= IMAGES && done == queued && !bad && got == BYTES && !wrong_bytes && !(UART_STATUS & 8) && !diff && n_timer > 5 && n_npu && n_uart;
  puts_(ok ? "PASS\n" : "FAIL\n");
  return !ok;
}
