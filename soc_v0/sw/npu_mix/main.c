// npu_mix : the Sobel coprocessor and the NPU at the same time, both use the memory channel. Two
// sizes: for a line of 64 pixels the Sobel makes 16 reads and 16 writes and pauses, so nobody would
// notice if it could do more than 32 in a row; a line of 320 is 80 and 80. sim/npu_snoop.sv watches
// the turns.
#include "testing.h"
#include "nice.h"
#define PIXELS (320 * 24)                                 // the larger one
static npu_image_t in[2];
static npu_result_t out[2];
static uint8_t src[PIXELS] __attribute__((aligned(4))), sw[PIXELS] __attribute__((aligned(4))), hw[PIXELS] __attribute__((aligned(4)));

static uint32_t sobel(const int W, const int H) {                             // the same as the coprocessor, threshold 0
  uint32_t nz = 0;
  for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
    int v = 0;
    if (x && y && x < W - 1 && y < H - 1) {
      const uint8_t *p = src + y * W + x;
      int gx = p[-W + 1] + 2 * p[1] + p[W + 1] - p[-W - 1] - 2 * p[-1] - p[W - 1], gy = p[W - 1] + 2 * p[W] + p[W + 1] - p[-W - 1] - 2 * p[-W] - p[-W + 1];
      v = (gx < 0 ? -gx : gx) + (gy < 0 ? -gy : gy); if (v > 255) v = 255;
    }
    sw[y * W + x] = v; nz += v != 0;
  }
  return nz;
}
// `times` two images; the Sobel runs as long as the NPU is busy, at least `least` times. Number of
// things that are wrong
static uint32_t both(const int W, const int H, int times, uint32_t least) {
  uint32_t s = 1, runs = 0, bad = 0, diff = 0, alone, most = 0;
  for (int i = 0; i < W * H; i++) { s = s * 1103515245u + 12345u; src[i] = (i / W * 3 + i % W * 2 + (s >> 28)) & 255; }
  uint32_t nz = sobel(W, H);
  conv_cfg(W, H, 0); conv_addr(src, hw);
  if (conv_run(0, H) != nz) diff++;
  alone = conv_cycles();
  for (int k = 0; k < times; k++) {
    for (int i = 0; i < 2; i++) if (npu_start(&in[i], &out[i])) bad++;
    while ((NPU_STATUS & NPU_BUSY) && !npu_error()) {
      for (int i = 0; i < W * H / 4; i++) ((uint32_t *)hw)[i] = 0x55555555;
      npu_barrier();
      if (conv_run(0, H) != nz) diff++;
      uint32_t c = conv_cycles(); if (c > most) most = c;
      for (int i = 0; i < W * H / 4; i++) diff += ((uint32_t *)hw)[i] != ((uint32_t *)sw)[i];
      runs++;
    }
    for (int i = 0; i < 2; i++) { int c = npu_wait(); if (c < 0) bad++; else printf_("image: %d cycles\n", c); bad += wrong(&out[i], i) != 0; }
  }
  printf_("%d x %d: %u Sobel runs, %u words different; %u cycles alone, at most %u with the NPU; %u images wrong\n", W, H, runs, diff, alone, most, bad);
  return diff + bad + (runs < least) + (most <= alone);
}
int main(void) {
  // npu_init() clears the NPU and would hide a reset that does not reach it
  int fresh = NPU_CTRL == 0 && NPU_STATUS == 0x20 && NPU_IRQ == 0;
  printf_("\nNPU at the start: %s\n", fresh ? "as after a reset" : "in use before");
  for (int i = 0; i < 2; i++) npu_image(npu_photos[i], &in[i]);
  if (npu_init(npu_weights)) return 1;
  uint32_t bad = both(64, 64, 2, 20);
  bad += both(320, 24, 1, 10);
  puts_(bad ? "FAIL\n" : "PASS\n");
  return bad != 0;
}
