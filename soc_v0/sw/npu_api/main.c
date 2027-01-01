// npu_api : the registers as the CPU sees them (soc_v0 spec, "地址"), and the functions of the
// driver in the cases the other programs do not meet.
#include "testing.h"
#define AT(a, value) (REG32(a) == (value))
static npu_image_t in, in2;
static npu_result_t out;
static uint8_t odd[NPU_PIXELS + 4] __attribute__((aligned(4)));
static int bad;

static void expect(const char *what, int good) { printf_("%s: %s\n", what, good ? "ok" : "WRONG"); bad += !good; }
static int best(const int8_t *score) {                    // the unused bytes hold what must not count
  npu_result_t r;
  for (int i = 0; i < 10; i++) { r.c[i].score = score[i]; for (int k = 0; k < 7; k++) r.c[i].unused[k] = 127 - i; }
  return npu_class(&r);
}
static void addresses(void) {
  int good = 1;
  NPU_STOP = 0; NPU_WGT_ADDR = 0x80012380u;
  // every 256 bytes again, in all of the 4 KB: written at one place, read at the others
  for (uint32_t k = 0; k < 16; k++) {
    REG32(NPU_BASE + 0x100 * k + 0x14) = k + 1;
    for (uint32_t j = 0; j < 16; j++) good &= AT(NPU_BASE + 0x100 * j + 0x14, k + 1) && AT(NPU_BASE + 0x100 * j + 0x08, 0x80012380u);
  }
  expect("registers again every 256 bytes", good);
  // nobody is there: reads 0, a write does nothing
  static const uint32_t NOBODY[] = {0x10003000u, 0x10003F00u, 0x10004000u, 0x10006000u, 0x1000A000u, 0x10012000u, 0x11002000u, 0x12002000u};
  NPU_STOP = 5; good = 1;
  for (unsigned i = 0; i < sizeof NOBODY / 4; i++) {
    REG32(NOBODY[i] + 0x14) = 0x7F; REG32(NOBODY[i] + 0x08) = 0x80000080u;
    good &= AT(NOBODY[i] + 0x14, 0) && AT(NOBODY[i] + 0x08, 0) && AT(NOBODY[i] + 0x04, 0);
  }
  expect("other addresses read 0", good);
  expect("other addresses: a write does nothing", NPU_STOP == 5 && NPU_WGT_ADDR == 0x80012380u);
  // and the NPU does not answer for the GPIO below it
  GPIO_LED = 9; expect("GPIO still there", GPIO_LED == 9 && SYS_CLKHZ != 0 && NPU_STOP == 5); GPIO_LED = 0;
  NPU_STOP = 0; *(volatile uint8_t *)(NPU_BASE + 0x14) = 0x55;
  expect("a byte written changes the whole register", NPU_STOP == 0x55);
  *(volatile uint8_t *)(NPU_BASE + 0x08) = 0x80;
  expect("the same for an address", NPU_WGT_ADDR == 0x80808080u);
  NPU_STOP = 0;
}
// one image after npu_init(), whatever was in the registers before
static int image_right(void) {
  for (int i = 0; i < 10; i++) out.c[i].score = 99;
  return !npu_init(npu_weights) && !npu_start(&in, &out) && npu_wait() > 0 && !wrong(&out, 0);
}
int main(void) {
  static const int8_t V[][10] = {{5, 1, 2, 3, 4, 0, -1, -2, -3, -4}, {1, 2, 3, 4, -128, -5, -6, 0, 6, 7}, {-9, -8, -7, -6, -5, -4, -3, -2, -128, -10}, {-128, -127, -126, -125, 127, -1, 126, 0, 1, 2}};
  static const uint8_t RIGHT[] = {0, 9, 7, 4};
  int good = 1;
  puts_("\n");
  addresses();
  for (unsigned i = 0; i < sizeof RIGHT; i++) good &= best(V[i]) == RIGHT[i];
  expect("npu_class", good);
  // pixel - 128, wherever the picture starts
  for (int k = 0; k < 4; k++) {
    for (int i = 0; i < NPU_PIXELS; i++) odd[i + k] = npu_photos[0][i];
    npu_image(odd + k, &in2); good = 1;
    for (int i = 0; i < NPU_PIXELS; i++) good &= ((int8_t *)in2.w)[i] == npu_photos[0][i] - 128;
    printf_("npu_image, address + %d: %s\n", k, good ? "ok" : "WRONG"); bad += !good;
  }
  npu_image(npu_photos[0], &in);
  // STOP left behind by another program: npu_init() must switch it off, or the image never ends
  uint32_t limit = npu_limit; npu_limit = 1000000;
  NPU_STOP = 0x80 | 1;
  expect("npu_init after STOP was on", image_right());
  // the same for the places in the buffer: with these values every score would be wrong, without an error
  NPU_IMG_BUF = NPU_BUF(0, 8);
  expect("npu_init after IMG_BUF was changed", image_right());
  NPU_RES_BUF = NPU_BUF(100, 1);
  expect("npu_init after RES_BUF was changed", image_right());
  // stopped after layer 1, it does not go on: npu_wait() must give up, not before its time
  puts_("npu_wait, the image never ends: "); uart_flush();
  npu_limit = 150000;
  npu_init(npu_weights); NPU_STOP = 0x80 | 1; npu_start(&in, &out);
  uint32_t t = csr_read(mcycle); int e = npu_wait(); t = csr_read(mcycle) - t;
  good = e == NPU_TIMEOUT && t >= npu_limit && t < npu_limit + 1000 && (NPU_STATUS & NPU_STOPPED);
  puts_(good ? "gives up, ok\n" : "WRONG\n"); bad += !good;
  npu_limit = limit;
  expect("works afterwards", image_right());
  puts_(bad ? "FAIL\n" : "PASS\n");
  return bad != 0;
}
