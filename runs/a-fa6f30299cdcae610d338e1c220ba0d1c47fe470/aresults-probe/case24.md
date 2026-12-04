## Core triage: karchive_fuzzer, SIGABRT, 1 thread
glibc said: "*** Error in `/out/karchive_fuzzer': free(): invalid next size (normal): 0x0000000039bf7fb0 ***"

### Most likely cause
- **Heap corruption detected by glibc** ("*** Error in `/out/karchive_fuzzer': free(): invalid next size (normal): 0x0000000039bf7fb0 ***") in `KCompressionDevice::seek (kcompressiondevice.cpp:252)`, which frees the block at 0x7ffdfe3c4038. Its header's size field is 0x7ffdfe3c42c8 (not a valid size). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): karchive_fuzzer

### Stack of thread 1 (LWP 11534), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x57f3a
    #3  libc.so.6+0x60aca
    #4  libc.so.6!free
  > #5  KCompressionDevice::seek (kcompressiondevice.cpp:252)
  > #6  KTar::openArchive (ktar.cpp:508)
  > #7  LLVMFuzzerTestOneInput (karchive_fuzzer.cc:61)
  > #8  ExecuteCallback (FuzzerLoop.cpp:556)
  > #9  RunOneTest (FuzzerDriver.cpp:286)
  > #10 FuzzerDriver (FuzzerDriver.cpp:767)
  > #11 main (FuzzerMain.cpp:19)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
