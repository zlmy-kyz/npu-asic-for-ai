// npu.h : driver of the NPU in the SoC (soc_v0 spec, "软件"). Registers: npu_v0 spec, "寄存器".
//
//   npu_init(weights);                       // once, and after every error
//   npu_image(rgb, in);                      // 3 x 32 x 32 bytes, red, green, blue
//   while (npu_start(in, &out) == NPU_FULL) ; // at most two images are queued
//   int cycles = npu_wait();                 // the oldest one that was not waited for; < 0: error
//   int best = npu_class(&out);
//
// There is no data cache and the write buffer of the CPU keeps the order, so an image that was
// written before npu_start() is in the RAM when the NPU looks for it. Only the compiler has to
// be told (npu_barrier). Do not touch an image or a result while the NPU has it.
// npu_start() and npu_wait() do not expect to be interrupted by each other.
// When a program ends, sys_reboot() clears the NPU (sw/common/lib.c): images that are not finished
// are lost, and the next program finds the NPU at rest, without an interrupt.
#pragma once
#include "soc.h"

#define NPU_BASE     0x10002000u
#define NPU_CTRL     REG32(NPU_BASE + 0x00)
#define NPU_STATUS   REG32(NPU_BASE + 0x04)
#define NPU_WGT_ADDR REG32(NPU_BASE + 0x08)
#define NPU_IMG_ADDR REG32(NPU_BASE + 0x0C)
#define NPU_RES_ADDR REG32(NPU_BASE + 0x10)      // a write queues an image
#define NPU_STOP     REG32(NPU_BASE + 0x14)
#define NPU_CYCLES   REG32(NPU_BASE + 0x18)
#define NPU_IRQ      REG32(NPU_BASE + 0x1C)      // causes; write 1 to clear
#define NPU_DUMP_SRC REG32(NPU_BASE + 0x20)
#define NPU_DUMP_DST REG32(NPU_BASE + 0x24)      // a write starts
#define NPU_IMG_BUF  REG32(NPU_BASE + 0x28)      // where the image goes in the buffer of the NPU, NPU_BUF()
#define NPU_RES_BUF  REG32(NPU_BASE + 0x2C)      // and where the result is
#define NPU_BUF(word, words) ((uint32_t)(words) << 16 | (word))

enum { NPU_RUN = 1, NPU_IRQ_ON = 4, NPU_CLEAR = 8 };                                     // CTRL
enum { NPU_BUSY = 1, NPU_STOPPED = 2, NPU_BAD_HEAD = 4, NPU_BAD_MEM = 8 };               // STATUS
enum { NPU_DONE = 1, NPU_AT_STOP = 2, NPU_ERROR = 4, NPU_DUMPED = 8 };                   // IRQ
enum { NPU_FULL = -1, NPU_ERR_ALIGN = -2, NPU_ERR_HEAD = -3, NPU_ERR_MEM = -4, NPU_TIMEOUT = -5 };

#define NPU_PIXELS 3072
typedef struct { uint32_t w[NPU_PIXELS / 4]; } __attribute__((aligned(8))) npu_image_t;
typedef struct { struct { int8_t score; int8_t unused[7]; } c[10]; } __attribute__((aligned(8))) npu_result_t;

extern uint32_t npu_limit;                                // cycles npu_init() and npu_wait() wait at most
#define npu_barrier() __asm__ volatile("" ::: "memory")

int  npu_init(const void *weights);                       // 0, or an error
void npu_image(const uint8_t *rgb, npu_image_t *image);   // pixel - 128
int  npu_start(const npu_image_t *image, npu_result_t *result);      // 0, NPU_FULL, or an error
int  npu_error(void);                                     // 0, NPU_ERR_HEAD or NPU_ERR_MEM
int  npu_wait(void);                                      // cycles of the image, or an error
int  npu_class(const npu_result_t *result);               // 0 .. 9, the best score
