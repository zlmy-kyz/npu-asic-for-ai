// npu_err : addresses outside the RAM and wrong weights. The NPU must stop, say why, raise its
// interrupt, leave the RAM alone, and work again after npu_init().
#include "testing.h"
static npu_image_t in;
static npu_result_t out, guard;
static int bad;

static void expect(const char *what, int good) { printf_("%s: %s\n", what, good ? "ok" : "WRONG"); bad += !good; }
static int pending(void) { return csr_read(mip) >> 11 & 1; }           // the line to the CPU; nothing is enabled there
static int good_image(void) {
  for (int i = 0; i < 10; i++) out.c[i].score = 99;
  return !npu_init(npu_weights) && !npu_start(&in, &out) && npu_wait() > 0 && !wrong(&out, 0);
}
static int fails(const void *w, const void *image, const void *result, int error) {
  if (npu_init(w) || pending()) return 0;                 // from here on wrong weights are noticed at any time
  NPU_CTRL = NPU_RUN | NPU_IRQ_ON;
  NPU_IMG_ADDR = (uint32_t)image; NPU_RES_ADDR = (uint32_t)result;
  int e = npu_wait(), line = pending(), cause = NPU_IRQ;
  NPU_CTRL = NPU_RUN;                                     // not enabled: line off, cause kept
  for (int i = 0; i < 20; i++) __asm__ volatile("nop");
  return e == error && line && cause == NPU_ERROR && !pending() && NPU_IRQ == NPU_ERROR && npu_start(&in, &out) == error;
}
static int guard_untouched(void) { for (int i = 0; i < 20; i++) if (((uint32_t *)&guard)[i] != 0xA5A50000u + i) return 0; return 1; }
// two images can be queued, not three
static int third_refused(void) {
  static npu_result_t second;
  if (npu_init(npu_weights) || npu_start(&in, &out) || npu_start(&in, &second)) return 0;
  int full = npu_start(&in, &guard) == NPU_FULL;
  return full && npu_wait() > 0 && npu_wait() > 0 && !wrong(&out, 0) && !wrong(&second, 0) && !(NPU_STATUS & NPU_BUSY);
}
// the same place in the RAM if only the low 18 address bits were looked at
#define OUTSIDE(p, hi) ((const void *)(((uint32_t)(p) & 0x3FFFF) | (hi)))

int main(void) {
  static const uint32_t HI[] = {0x00000000u, 0x80040000u, 0x7FFC0000u, 0xC0000000u, 0x10000000u};
  npu_image(npu_photos[0], &in);
  for (int i = 0; i < 20; i++) ((uint32_t *)&guard)[i] = 0xA5A50000u + i;
  expect("good image", good_image());
  expect("third image refused", third_refused() && guard_untouched());
  expect("weights not aligned", npu_init(npu_weights + 8) == NPU_ERR_ALIGN);
  for (int i = 0; i < 5; i++) {
    printf_("outside, %08x\n", HI[i]);
    expect("  weights", fails(OUTSIDE(npu_weights, HI[i]), &in, &out, NPU_ERR_MEM));
    expect("  image", fails(npu_weights, OUTSIDE(&in, HI[i]), &out, NPU_ERR_MEM));
    if (i < 2) expect("  result", fails(npu_weights, &in, OUTSIDE(&guard, HI[i]), NPU_ERR_MEM) && guard_untouched());
  }
  expect("wrong header", fails(npu_weights + 128, &in, &out, NPU_ERR_HEAD));
  expect("good image afterwards", good_image());
  puts_(bad ? "FAIL\n" : "PASS\n");
  return bad != 0;
}
