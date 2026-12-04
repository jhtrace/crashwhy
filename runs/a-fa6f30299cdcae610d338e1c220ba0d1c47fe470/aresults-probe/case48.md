## Core triage: ffmpeg_AV_CODEC_ID_VP9_fuzzer, SIGSEGV, 1 thread
Fault address: 0x7ffe1936d020

### Most likely cause
- **SIGSEGV** reading 0x7ffe1936d020 in `do_bilin_2d_c (vp9dsp_template.c:2189)`.

Your modules (have debug info): ffmpeg_AV_CODEC_ID_VP9_fuzzer

### Stack of thread 1 (LWP 139554), which got the signal
  > #0  do_bilin_2d_c (vp9dsp_template.c:2189)
  > #1  put_bilin_2d_hv_c (vp9dsp_template.c:2205)
  > #2  put_bilin_16hv_c (vp9dsp_template.c:2254)
  > #3  mc_chroma_unscaled (vp9recon.c:365)
  > #4  inter_pred_16bpp (vp9_mc_template.c:418)
  > #5  inter_recon (vp9recon.c:580)
  > #6  ff_vp9_inter_recon_16bpp (vp9recon.c:638)
  > #7  ff_vp9_decode_block (vp9block.c:1391)
  > #8  decode_sb (vp9.c:953)
  > #9  decode_sb (vp9.c:968)
  > #10 vp9_decode_frame (vp9.c:1314)
  > #11 decode_simple_internal (decode.c:417)
    ... 10 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
