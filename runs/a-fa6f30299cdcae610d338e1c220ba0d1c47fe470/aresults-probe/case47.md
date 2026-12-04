## Core triage: libpng_read_fuzzer, SIGABRT, 1 thread
glibc said: "*** Error in `/out/libpng_read_fuzzer': free(): invalid next size (fast): 0x000000003296a060 ***"

### Most likely cause
- **Heap corruption detected by glibc** ("*** Error in `/out/libpng_read_fuzzer': free(): invalid next size (fast): 0x000000003296a060 ***") in `LLVMFuzzerTestOneInput (libpng_read_fuzzer.cc:145)`, which frees the block at 0x329698e0. Its header's size field is 0x481. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): libpng_read_fuzzer

### Stack of thread 1 (LWP 3294), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x57f3a
    #3  libc.so.6+0x60aca
    #4  libc.so.6!free
  > #5  LLVMFuzzerTestOneInput (libpng_read_fuzzer.cc:145)
  > #6  fuzzer::Fuzzer::ExecuteCallback (FuzzerLoop.cpp:465)
  > #7  fuzzer::RunOneTest (FuzzerDriver.cpp:273)
  > #8  fuzzer::FuzzerDriver (FuzzerDriver.cpp:689)
  > #9  main (FuzzerMain.cpp:20)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
