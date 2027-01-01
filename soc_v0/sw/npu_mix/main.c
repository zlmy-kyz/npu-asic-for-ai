// npu_mix : the Sobel coprocessor and the NPU at the same time, both use the memory channel.
#include "testing.h"
#include "nice.h"
#define W 64
#define H 64
static npu_image_t in[2];
static npu_result_t out[2];
static uint8_t src[W * H] __attribute__((aligned(4))), sw[W * H] __attribute__((aligned(4))), hw[W * H] __attribute__((aligned(4)));

static uint32_t sobel(void) {                             // the same as the coprocessor, threshold 0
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
int main(void) {
  // npu_init() clears the NPU and would hide a reset that does not reach it. Started again by the
  // boot program, without a reset, "in use before" is right.
  int fresh = NPU_CTRL == 0 && NPU_STATUS == 0x20 && NPU_IRQ == 0;
  printf_("\nNPU at the start: %s\n", fresh ? "as after a reset" : "in use before");
  uint32_t s = 1, runs = 0, bad = 0, diff = 0, alone, most = 0;
  for (int i = 0; i < W * H; i++) { s = s * 1103515245u + 12345u; src[i] = (i / W * 3 + i % W * 2 + (s >> 28)) & 255; }
  uint32_t nz = sobel();
  conv_cfg(W, H, 0); conv_addr(src, hw);
  if (conv_run(0, H) != nz) diff++;
  alone = conv_cycles();
  for (int i = 0; i < 2; i++) npu_image(npu_photos[i], &in[i]);
  if (npu_init(npu_weights)) return 1;
  for (int k = 0; k < 2; k++) {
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
  printf_("%u Sobel runs, %u words different; %u cycles alone, at most %u with the NPU; %u images wrong\n", runs, diff, alone, most, bad);
  int ok = runs > 20 && !diff && !bad && most > alone;
  puts_(ok ? "PASS\n" : "FAIL\n");
  return !ok;
}
