## Core triage: fuzzer_seek, SIGABRT, 1 thread
glibc said: "free(): invalid pointer"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): invalid pointer") in `FLAC__ogg_decoder_aspect_finish (ogg_decoder_aspect.c:187)`. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): fuzzer_seek

### Stack of thread 1 (LWP 13745), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x744fc
  > #5  FLAC__ogg_decoder_aspect_finish (ogg_decoder_aspect.c:187)
  > #6  FLAC__stream_decoder_finish (stream_decoder.c:653)
  > #7  LLVMFuzzerTestOneInput (seek.cc:204)
  > #8  ExecuteCallback (FuzzerLoop.cpp:614)
  > #9  RunOneTest (FuzzerDriver.cpp:327)
  > #10 FuzzerDriver (FuzzerDriver.cpp:862)
  > #11 main (FuzzerMain.cpp:20)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
