## Core triage: coder_MVG_fuzzer, SIGABRT, 1 thread
glibc said: "*** Error in `/out/coder_MVG_fuzzer': corrupted size vs. prev_size: 0x000000000706f250 ***"

### Most likely cause
- **Heap corruption detected by glibc** ("*** Error in `/out/coder_MVG_fuzzer': corrupted size vs. prev_size: 0x000000000706f250 ***") in `MagickPanicSignalHandler (magick.c:827)`. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): coder_MVG_fuzzer

### Stack of thread 1 (LWP 57044), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
  > #2  MagickPanicSignalHandler (magick.c:827)
    #3  <signal handler called>
    #4  libc.so.6!raise
    #5  libc.so.6!abort
    #6  libc.so.6+0x57f3a
    #7  libc.so.6+0x5f12c
    #8  libc.so.6+0x6242e
    #9  libc.so.6!malloc
  > #10 ConvertPathToPolygon (render.c:601)
  > #11 DrawPolygonPrimitive (render.c:4772)
    ... 11 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
