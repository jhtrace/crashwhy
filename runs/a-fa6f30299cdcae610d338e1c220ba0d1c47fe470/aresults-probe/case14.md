## Core triage: fuzz_rfc1035, SIGABRT, 1 thread
glibc said: "*** Error in `/out/fuzz_rfc1035': free(): invalid next size (fast): 0x00000000328dea70 ***"

### Most likely cause
- **Heap corruption detected by glibc** ("*** Error in `/out/fuzz_rfc1035': free(): invalid next size (fast): 0x00000000328dea70 ***") in `gb_cleanup (fuzz_header.h:36)`. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): fuzz_rfc1035

### Stack of thread 1 (LWP 234), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x57f4a
    #3  libc.so.6+0x60ada
    #4  libc.so.6!free
  > #5  gb_cleanup (fuzz_header.h:36)
  > #6  LLVMFuzzerTestOneInput (fuzz_rfc1035.c:268)
  > #7  ExecuteCallback (FuzzerLoop.cpp:599)
  > #8  RunOneTest (FuzzerDriver.cpp:323)
  > #9  FuzzerDriver (FuzzerDriver.cpp:856)
  > #10 main (FuzzerMain.cpp:20)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
