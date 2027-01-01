// data.inc : weights, photos and right results from make_data.py, for the .S file of a program.
// PHOTOS = how many.
    .section .rodata
    .balign 128
    .globl npu_weights, npu_photos, npu_right
npu_weights: .incbin "weights.bin"
    .balign 8
npu_photos:  .incbin "photos.bin", 0, 3072 * PHOTOS
npu_right:   .incbin "results.bin", 0, 10 * PHOTOS
