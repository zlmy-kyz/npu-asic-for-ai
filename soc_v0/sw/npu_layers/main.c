// npu_layers : one photo, stopped after every layer; the whole result of the layer is moved into
// the RAM and compared with the reference.
#include "testing.h"
#include "layers.h"                                       // from make_data.py
extern const int8_t npu_expect[];
static npu_image_t in;
static npu_result_t out;
static int8_t dump[LAYERS_MAX_WORDS][8] __attribute__((aligned(8)));

static int until(volatile uint32_t *reg, uint32_t bit) {
  uint32_t t = csr_read(mcycle);
  while (!(*reg & bit)) if (npu_error() || csr_read(mcycle) - t > 2000000) return 1;
  return 0;
}
int main(void) {
  int bad = 0;
  npu_image(npu_photos[0], &in);
  if (npu_init(npu_weights)) return 1;
  NPU_STOP = 0x80 | 1;
  if (npu_start(&in, &out)) return 1;
  for (int n = 1; n <= LAYERS; n++) {
    const layer_t *l = &layers[n - 1]; int diff = 0;
    if (until(&NPU_STATUS, NPU_STOPPED)) { printf_("layer %d: does not stop, status %x\n", n, NPU_STATUS); return 1; }
    NPU_IRQ = 0xF;
    NPU_DUMP_SRC = l->address | (uint32_t)l->words << 16;
    NPU_DUMP_DST = (uint32_t)dump;
    if (until(&NPU_IRQ, NPU_DUMPED)) { printf_("layer %d: no dump, status %x\n", n, NPU_STATUS); return 1; }
    npu_barrier();
    const int8_t *e = npu_expect + l->offset;
    for (int i = 0; i < l->used; i++) for (int k = 0; k < l->valid; k++) diff += dump[i][k] != e[8 * i + k];
    printf_("layer %d: %d words, %d bytes wrong\n", n, l->used, diff);
    bad |= diff;
    NPU_STOP = 0x100 | 0x80 | (n + 1);                    // go on; there is no layer 12
  }
  if (npu_wait() < 0 || wrong(&out, 0)) bad = 1;
  puts_(bad ? "FAIL\n" : "PASS\n");
  return bad != 0;
}
