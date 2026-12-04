## Core triage: secilc-fuzzer, SIGABRT, 1 thread
glibc said: "*** Error in `/out/secilc-fuzzer': double free or corruption (!prev): 0x00000000318163d0 ***"

### Most likely cause
- **Heap corruption detected by glibc** ("*** Error in `/out/secilc-fuzzer': double free or corruption (!prev): 0x00000000318163d0 ***") in `cil_binary_create_allocated_pdb (cil_binary.c:5045)`. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): secilc-fuzzer

### Stack of thread 1 (LWP 1643), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x57f4a
    #3  libc.so.6+0x60ada
    #4  libc.so.6!free
  > #5  cil_binary_create_allocated_pdb (cil_binary.c:5045)
  > #6  cil_binary_create (cil_binary.c:4323)
  > #7  cil_build_policydb (cil.c:580)
  > #8  LLVMFuzzerTestOneInput (secilc-fuzzer.c:62)
  > #9  ExecuteCallback (FuzzerLoop.cpp:599)
  > #10 RunOneTest (FuzzerDriver.cpp:323)
  > #11 FuzzerDriver (FuzzerDriver.cpp:856)
    ... 1 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
