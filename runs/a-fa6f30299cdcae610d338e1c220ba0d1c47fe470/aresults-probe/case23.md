## Core triage: avc_dec_fuzzer, SIGABRT, 1 thread
glibc said: "*** Error in `/out/avc_dec_fuzzer': free(): invalid next size (normal): 0x09d71780 ***"

### Most likely cause
- **Heap corruption detected by glibc** ("*** Error in `/out/avc_dec_fuzzer': free(): invalid next size (normal): 0x09d71780 ***"). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): librt.so.1
Other vendors' modules (no debug info): avc_dec_fuzzer

### Stack of thread 1 (LWP 573), which got the signal
    #0  ?? (0xf32c91ec, no module)
    #1  libc.so.6!raise
    #2  libc.so.6!abort
    #3  libc.so.6+0x4f06c
    #4  libc.so.6+0x55047
    #5  libc.so.6+0x55871
    #6  avc_dec_fuzzer!iv_aligned_free
    #7  avc_dec_fuzzer!ih264d_free_dynamic_bufs
    #8  avc_dec_fuzzer!ih264d_delete
    #9  avc_dec_fuzzer!ih264d_api_function
    #10 avc_dec_fuzzer!Codec::deleteCodec
    #11 avc_dec_fuzzer!LLVMFuzzerTestOneInput
    ... 4 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
