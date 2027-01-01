// npu_test : 32 photos one after the other, then the NPU and work for the CPU at the same time.
#include "testing.h"
#define N 32
static npu_image_t in[2];
static npu_result_t out[2];

int main(void) {
  int bad = 0, c, lo = 1 << 30, hi = 0;
  printf_("\nNPU test, %u photos, clock %u Hz\n", N, SYS_CLKHZ);
  if ((c = npu_init(npu_weights))) { printf_("npu_init: %d\n", c); return 1; }
  for (int q = 0, d = 0; d < N; d++) {
    for (; q < N && q < d + 2; q++) {
      npu_image(npu_photos[q], &in[q % 2]);
      if ((c = npu_start(&in[q % 2], &out[q % 2]))) { printf_("npu_start %d: %d\n", q, c); return 1; }
    }
    if ((c = npu_wait()) < 0) { printf_("npu_wait %d: %d\n", d, c); return 1; }
    if (wrong(&out[d % 2], d)) { bad++; printf_("photo %d: wrong\n", d); }
    if (d < 4) printf_("photo %d: class %d, %d cycles\n", d, npu_class(&out[d % 2]), c);
    if (d && c < lo) lo = c;                              // the first one waits for the weights
    if (d && c > hi) hi = c;
  }
  printf_("%d photos, %d wrong, %d to %d cycles\n", N, bad, lo, hi);

  uint32_t t = csr_read(mcycle), ref = work(1), alone = csr_read(mcycle) - t, with = 0; int rounds = 0, diff = 0;
  for (int i = 0; i < 2; i++) { npu_image(npu_photos[i], &in[i]); if (npu_start(&in[i], &out[i])) bad++; }
  while ((NPU_STATUS & NPU_BUSY) && !npu_error()) {
    t = csr_read(mcycle); diff += work(1) != ref; t = csr_read(mcycle) - t;
    if (NPU_STATUS & NPU_BUSY) { with += t; rounds++; }
  }
  for (int i = 0; i < 2; i++) { if (npu_wait() < 0) bad++; bad += wrong(&out[i], i) != 0; }
  if (!rounds) bad++; else printf_("CPU at the same time: %u cycles instead of %u, %d rounds, %d different\n", with / rounds, alone, rounds, diff);
  puts_(bad || diff || hi > 203000 ? "FAIL\n" : "PASS\n");
  return bad || diff || hi > 203000;
}
