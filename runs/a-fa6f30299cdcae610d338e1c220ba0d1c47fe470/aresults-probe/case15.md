## Core triage: fuzz_sudoers, SIGABRT, 1 thread
glibc said: "*** Error in `/out/fuzz_sudoers': corrupted size vs. prev_size: 0x000000002a876df0 ***"

### Most likely cause
- **Heap corruption detected by glibc** ("*** Error in `/out/fuzz_sudoers': corrupted size vs. prev_size: 0x000000002a876df0 ***") in `LLVMFuzzerTestOneInput (fuzz_sudoers.c:59)`, which frees the block at 0x2a875ee0. Its header's size field is 0x121. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): fuzz_sudoers

### Stack of thread 1 (LWP 22265), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x57f4a
    #3  libc.so.6+0x5f13c
    #4  libc.so.6+0x60dd8
    #5  libc.so.6!free
    #6  libc.so.6!_IO_setb
    #7  libc.so.6!_IO_file_close_it
    #8  libc.so.6!fclose
  > #9  LLVMFuzzerTestOneInput (fuzz_sudoers.c:59)
  > #10 ExecuteCallback (FuzzerLoop.cpp:599)
  > #11 RunOneTest (FuzzerDriver.cpp:323)
    ... 2 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
