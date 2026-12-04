## Core triage: ftfuzzer, SIGABRT, 1 thread
glibc said: "free(): invalid pointer"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): invalid pointer") in `ft_mem_free (ftutil.c:172)`, which frees the block at 0x558079d583c0. Its header's size field is 0x31. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): ftfuzzer

### Stack of thread 1 (LWP 3461), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac36
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x744fc
  > #5  ft_mem_free (ftutil.c:172)
  > #6  destroy_face (ftobjs.c:982)
  > #7  FT_Done_Face (ftobjs.c:2573)
  > #8  LLVMFuzzerTestOneInput (ftfuzzer.cc:380)
  > #9  ExecuteCallback (FuzzerLoop.cpp:614)
  > #10 RunOneTest (FuzzerDriver.cpp:327)
  > #11 FuzzerDriver (FuzzerDriver.cpp:862)
    ... 1 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
