warning: (Internal error: pc 0x447e63 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x447d40 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x447e63 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x447e63 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x447e63 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43922a in read in CU, but not in symtab.)
warning: (Internal error: pc 0x447e63 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x447e63 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x447e63 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43922a in read in CU, but not in symtab.)
warning: (Internal error: pc 0x436cb0 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43922a in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43922a in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43922a in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43922a in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43922a in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43922a in read in CU, but not in symtab.)
## Core triage: dav1d_fuzzer_mt, SIGABRT, 5 threads
glibc said: "double free or corruption (out)"

### Most likely cause
- **Heap corruption detected by glibc** ("double free or corruption (out)"). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): dav1d_fuzzer_mt

### Stack of thread 1 (LWP 382), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6adbe
    #3  libc.so.6+0x72e4c
    #4  libc.so.6+0x74af0
    #5  libc.so.6+0x783dd

### Other threads
- 2 x blocked in a system call (I/O or wait) in libc.so.6+0x7211b (threads 3-4)
- 1 x waiting for a mutex in dav1d_worker_task (thread_task.c:440) (threads 2)
- 1 x waiting for another thread to exit in close_internal (lib.c:541) (threads 5)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
