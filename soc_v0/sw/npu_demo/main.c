// npu_demo : the PC sends a picture, the board answers what the NPU sees. soc_v0/tools/npu_board.py
//   PC     'I' and 3072 bytes, 32 x 32, red, green, blue
//   board  'K', 10 scores (int8), class (1 byte), 0, cycles (int32, < 0: error)
//   PC     'Q'  back to the boot program
#include "testing.h"
static uint8_t rgb[NPU_PIXELS] __attribute__((aligned(4)));
static npu_image_t in;
static npu_result_t out;

int main(void) {
  int c = npu_init(npu_weights);
  puts_("NPU READY\n");
  for (;;) {
    int k = uart_getc();
    if (k == 'Q') return 0;
    if (k != 'I') continue;
    for (int i = 0; i < NPU_PIXELS; i++) rgb[i] = uart_getc();
    npu_image(rgb, &in);
    c = npu_start(&in, &out);
    if (!c) c = npu_wait();
    uart_putc('K');
    for (int i = 0; i < 10; i++) uart_putc(out.c[i].score);
    uart_putc(npu_class(&out)); uart_putc(0);
    for (int i = 0; i < 4; i++) uart_putc(c >> 8 * i);
    if (c < 0) npu_init(npu_weights);
  }
}
