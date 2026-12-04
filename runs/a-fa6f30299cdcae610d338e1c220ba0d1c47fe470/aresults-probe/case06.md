## Core triage: ffmpeg_AV_CODEC_ID_VP9_fuzzer, SIGSEGV, 1 thread
Fault address: 0xe684020

### Most likely cause
- **SIGSEGV** reading 0xe684020 in `ff_vp9_put32_avx (vp9mc.asm:651)`.

Your modules (have debug info): ffmpeg_AV_CODEC_ID_VP9_fuzzer

### Stack of thread 1 (LWP 139518), which got the signal
  > #0  ff_vp9_put32_avx (vp9mc.asm:651)
  > #1  mc_chroma_unscaled (vp9recon.c:375)
  > #2  inter_pred_8bpp (vp9_mc_template.c:418)
  > #3  inter_recon (vp9recon.c:578)
  > #4  ff_vp9_inter_recon_8bpp (vp9recon.c:633)
  > #5  ff_vp9_decode_block (vp9block.c:1393)
  > #6  decode_sb (vp9.c:990)
  > #7  decode_sb (vp9.c:984)
  > #8  vp9_decode_frame (vp9.c:1314)
  > #9  decode_simple_internal (decode.c:417)
  > #10 decode_simple_receive_frame (decode.c:620)
  > #11 decode_receive_frame_internal (decode.c:638)
    ... 8 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
