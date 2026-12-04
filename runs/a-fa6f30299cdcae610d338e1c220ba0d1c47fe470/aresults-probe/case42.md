## Core triage: xaac_dec_fuzzer, SIGABRT, 1 thread
glibc said: "corrupted size vs. prev_size"

### Most likely cause
- **Heap corruption detected by glibc** ("corrupted size vs. prev_size") in `Codec::deInitXAACDecoder (xaac_dec_fuzzer.cpp:307)`, which frees the block at 0x29d22180. Its header's size field is 0x18010. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): xaac_dec_fuzzer

### Stack of thread 1 (LWP 1012), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x7333b
    #5  libc.so.6+0x7485b
  > #6  Codec::deInitXAACDecoder (xaac_dec_fuzzer.cpp:307)
  > #7  LLVMFuzzerTestOneInput (xaac_dec_fuzzer.cpp:876)
  > #8  ExecuteCallback (FuzzerLoop.cpp:611)
  > #9  RunOneTest (FuzzerDriver.cpp:324)
  > #10 FuzzerDriver (FuzzerDriver.cpp:860)
  > #11 main (FuzzerMain.cpp:20)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
