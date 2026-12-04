warning: (Internal error: pc 0x43f173 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43f050 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43f173 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43f173 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43f173 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43053c in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43f173 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43f173 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43f173 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43053c in read in CU, but not in symtab.)
warning: (Internal error: pc 0x42df60 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43053c in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43053c in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43053c in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43053c in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43053c in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43053c in read in CU, but not in symtab.)
## Core triage: cmsIT8_load_fuzzer, SIGABRT, 1 thread
glibc said: "double free or corruption (!prev)"

### Most likely cause
- **Heap corruption detected by glibc** ("double free or corruption (!prev)") in `_cmsFreeDefaultFn (cmserr.c:121)`. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): cmsIT8_load_fuzzer

### Stack of thread 1 (LWP 6545), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6adbe
    #3  libc.so.6+0x72e4c
    #4  libc.so.6+0x74afc
  > #5  _cmsFreeDefaultFn (cmserr.c:121)
  > #6  _cmsFree (cmserr.c:296)
  > #7  cmsIT8Free (cmscgats.c:1110)
  > #8  cmsIT8LoadFromMem (cmscgats.c:2439)
  > #9  LLVMFuzzerTestOneInput (cmsIT8_load_fuzzer.c:26)
  > #10 ExecuteCallback (FuzzerLoop.cpp:611)
  > #11 RunOneTest (FuzzerDriver.cpp:324)
    ... 2 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
