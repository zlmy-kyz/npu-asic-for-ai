// npu_long : M8 and M9 of soc_v1, for the board. One image after the other for as long as wanted, every
// result is compared; in between the CPU writes and reads a register of the NPU with random values, so
// that both clocks always have something to hand over. First it reads the time in seconds, 4 digits.
#include "testing.h"
#define PHOTOS 8
static npu_image_t in[PHOTOS];
static npu_result_t out[2];

int main(void) {
  uint32_t sec = 0, queued = 0, done = 0, bad = 0, acc = 0, diff = 0, s = 1, shown = 0, lo = ~0u, hi = 0;
  puts_("\nnpu_long, seconds? ");
  for (int i = 0; i < 4; i++) { int c = uart_getc_timeout(SYS_CLKHZ); if (c < '0' || c > '9') { sec = 2; break; } sec = sec * 10 + (c - '0'); }
  printf_("%u\n", sec);
  for (int i = 0; i < PHOTOS; i++) npu_image(npu_photos[i], &in[i]);
  if (npu_init(npu_weights)) { puts_("npu_init\nFAIL\n"); return 1; }
  const uint64_t hz = SYS_CLKHZ, t0 = rdcycle64();
  for (;;) {
    uint32_t t = (uint32_t)((rdcycle64() - t0) / hz);
    int stop = (t >= sec && queued >= 4) || bad + diff > 20;      // 0 seconds: four images, for the simulation
    while (!stop && queued < done + 2) { if (npu_start(&in[queued % PHOTOS], &out[queued % 2])) { bad++; break; } queued++; }
    for (int i = 0; i < 64; i++) {
      s = s * 1103515245u + 12345u; uint32_t v = s ^ s >> 16;
      NPU_DUMP_SRC = v; diff += NPU_DUMP_SRC != (v & 0x1FFF7FFFu);
    }
    acc++;                                                 // 128 accesses; one by one 32 bits are not enough for 30 minutes
    while ((NPU_STATUS >> 16) != (done & 0xFFFF)) {
      int c = npu_wait();
      if (c < 0) { printf_("npu_wait: %d after %u images\nFAIL\n", c, done); return 1; }
      bad += wrong(&out[done % 2], done % PHOTOS) != 0;
      if (done > 1) { if ((uint32_t)c < lo) lo = c; if ((uint32_t)c > hi) hi = c; }
      done++;
    }
    if (t >= shown + 10) { shown = t; printf_("%u s: %u images, %u wrong; %u x 128 accesses, %u wrong\n", t, done, bad, acc, diff); }
    if (stop && done == queued) break;
  }
  printf_("npu_long: %u s, %u images, %u wrong, %u to %u cycles; %u x 128 accesses to a register, %u wrong\n", sec, done, bad, lo, hi, acc, diff);
  puts_(bad || diff || done < 2 ? "FAIL\n" : "PASS\n");
  return bad || diff || done < 2;
}
