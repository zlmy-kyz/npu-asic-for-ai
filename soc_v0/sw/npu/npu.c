#include "npu.h"

uint32_t npu_limit = 20000000u;                           // an image takes about 202000
static uint32_t waited;                                   // images npu_wait() has reported

int npu_init(const void *weights) {
  uint32_t t = csr_read(mcycle);
  if ((uint32_t)weights & 127) return NPU_ERR_ALIGN;
  NPU_CTRL = NPU_CLEAR;
  while (NPU_CTRL & NPU_CLEAR) if (csr_read(mcycle) - t > npu_limit) return NPU_TIMEOUT;
  waited = 0;
  NPU_STOP = 0;                                           // a clear leaves these three as they are
  NPU_IMG_BUF = NPU_BUF(2048, 384);                       // ResNet-8, as after a reset
  NPU_RES_BUF = NPU_BUF(3056, 10);
  NPU_WGT_ADDR = (uint32_t)weights;
  npu_barrier();
  NPU_CTRL = NPU_RUN;
  return 0;
}

void npu_image(const uint8_t *rgb, npu_image_t *image) {
  if ((uint32_t)rgb & 3) for (int i = 0; i < NPU_PIXELS; i++) ((uint8_t *)image->w)[i] = rgb[i] ^ 0x80;
  else for (int i = 0; i < NPU_PIXELS / 4; i++) image->w[i] = ((const uint32_t *)rgb)[i] ^ 0x80808080u;
}

int npu_error(void) {
  uint32_t s = NPU_STATUS;
  return s & NPU_BAD_HEAD ? NPU_ERR_HEAD : s & NPU_BAD_MEM ? NPU_ERR_MEM : 0;
}

int npu_start(const npu_image_t *image, npu_result_t *result) {
  int e = npu_error();
  if (e) return e;
  if ((NPU_STATUS >> 4 & 3) == 0) return NPU_FULL;
  npu_barrier();                                          // the image must be written before
  NPU_IMG_ADDR = (uint32_t)image;
  NPU_RES_ADDR = (uint32_t)result;
  return 0;
}

int npu_wait(void) {
  uint32_t t = csr_read(mcycle);
  for (;;) {
    int e = npu_error();
    if (e) return e;
    if ((NPU_STATUS >> 16) != (waited & 0xFFFF)) break;
    if (csr_read(mcycle) - t > npu_limit) return NPU_TIMEOUT;
  }
  waited++;
  npu_barrier();                                          // the result must be read after
  return NPU_CYCLES;
}

int npu_class(const npu_result_t *result) {
  int best = 0;
  for (int i = 1; i < 10; i++) if (result->c[i].score > result->c[best].score) best = i;
  return best;
}
