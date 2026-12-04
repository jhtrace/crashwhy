## Core triage: round_trip_fuzzer, SIGABRT, 1 thread
glibc said: "free(): invalid pointer"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): invalid pointer") in `LLVMFuzzerTestOneInput (round_trip_fuzzer.c:111)`, which frees the block at 0x4ab5f8f. Its header's size field is 0x0 (not a valid size). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): round_trip_fuzzer

### Stack of thread 1 (LWP 85), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x744fc
  > #5  LLVMFuzzerTestOneInput (round_trip_fuzzer.c:111)
  > #6  ExecuteCallback (FuzzerLoop.cpp:611)
  > #7  RunOneTest (FuzzerDriver.cpp:324)
  > #8  FuzzerDriver (FuzzerDriver.cpp:860)
  > #9  main (FuzzerMain.cpp:20)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
