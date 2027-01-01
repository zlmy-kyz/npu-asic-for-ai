// testing.h : for the test programs
#pragma once
#include "npu.h"
extern const uint8_t npu_weights[], npu_photos[][NPU_PIXELS];
extern const int8_t  npu_right[][10];

static inline int wrong(const npu_result_t *r, int photo) {          // scores that are not right
  int n = 0;
  for (int i = 0; i < 10; i++) n += r->c[i].score != npu_right[photo][i];
  return n;
}
static inline uint32_t load32(const volatile void *p) { return *(const volatile uint32_t *)p; }

// work for the CPU, mostly loads and stores: fill, sort, add up. The result depends on every step.
#define WORK 512
__attribute__((noipa, unused)) static uint32_t work(uint32_t seed) {
  static uint32_t a[WORK]; uint32_t h = 0;
  for (int i = 0; i < WORK; i++) a[i] = seed = seed * 1103515245u + 12345u;
  for (int g = WORK / 2; g; g /= 2)
    for (int i = g; i < WORK; i++) { uint32_t v = a[i]; int j = i; for (; j >= g && a[j - g] > v; j -= g) a[j] = a[j - g]; a[j] = v; }
  for (int i = 0; i < WORK; i++) { ((uint8_t *)a)[i * 3 % (4 * WORK)] ^= h; h = h * 31 + a[i]; }
  return h;
}
