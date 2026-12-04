## Core triage: vpx_dec_fuzzer_vp9, SIGABRT, 1 thread
glibc said: "corrupted size vs. prev_size"

### Most likely cause
- **Heap corruption detected by glibc** ("corrupted size vs. prev_size") in `vp9_remove_common (vp9_alloccommon.c:171)`, which frees the block at 0x2e119040. Its header's size field is 0x2e119030 (not a valid size). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): vpx_dec_fuzzer_vp9

### Stack of thread 1 (LWP 3019), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x7333b
    #5  libc.so.6+0x7485b
  > #6  vp9_remove_common (vp9_alloccommon.c:171)
  > #7  vp9_decoder_remove (vp9_decoder.c:248)
  > #8  decoder_destroy (vp9_dx_iface.c:61)
  > #9  vpx_codec_destroy (vpx_codec.c:73)
  > #10 LLVMFuzzerTestOneInput (vpx_dec_fuzzer.cc:123)
  > #11 ExecuteCallback (FuzzerLoop.cpp:611)
    ... 3 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
