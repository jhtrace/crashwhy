## Core triage: libraw_fuzzer, SIGABRT, 1 thread
glibc said: "double free or corruption (!prev)"

### Most likely cause
- **Heap corruption detected by glibc** ("double free or corruption (!prev)") in `libraw_memmgr::free (libraw_alloc.h:70)`. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): libraw_fuzzer

### Stack of thread 1 (LWP 14354), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x7497c
  > #5  libraw_memmgr::free (libraw_alloc.h:70)
  > #6  LibRaw::free (utils_libraw.cpp:276)
  > #7  LibRaw::free_image (utils_libraw.cpp:346)
  > #8  LLVMFuzzerTestOneInput (libraw_fuzzer.cc:81)
  > #9  ExecuteCallback (FuzzerLoop.cpp:611)
  > #10 RunOneTest (FuzzerDriver.cpp:324)
  > #11 FuzzerDriver (FuzzerDriver.cpp:860)
    ... 1 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
