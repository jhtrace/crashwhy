## Core triage: fabd, SIGABRT, 22 threads
glibc said: "free(): invalid size"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): invalid size") in `TrimCache (app.cpp:120)`, which frees the block at 0x7f1620000bc0. Its header's size field is 0x6b6f206e6f3d (not a valid size). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.
- **What overwrote it:** the text "FABNET/2.1 route=EU-WEST-3 stats=on build=2026.11.30-rc4 node=fab-07 tls=on ok" runs from 0x7f1620000b70 over the block's header. The block it starts in holds 0x48 bytes; the text is 79 bytes with its NUL. It is the text of `g_banner`, used by `SendHello` (app.cpp:106) (which passes it to `BuildFrame`). Fix the copy so it stops at the size of the block it writes into.

Your modules (have debug info): fabd
Other vendors' modules (no debug info): libvendor.so

### Stack of thread 1 (LWP 3243), which got the signal
    #0  libc.so.6!__pthread_kill_implementation
    #1  libc.so.6!__pthread_kill_internal
    #2  libc.so.6!__GI___pthread_kill
    #3  libc.so.6!__GI_raise
    #4  libc.so.6!__GI_abort
    #5  libc.so.6!__libc_message_impl
    #6  libc.so.6!malloc_printerr
    #7  libc.so.6!_int_free
    #8  libc.so.6!__GI___libc_free
  > #9  TrimCache (app.cpp:120)
    #10 libstdc++.so.6+0x477f4

### Other threads
- 16 x waiting on a condition variable in PoolWorker (app.cpp:40) (threads 2-6, 9-10, 12-14, 16-21)
- 3 x sleeping in StatsPoller (app.cpp:47) (threads 7-8, 22)
- 1 x blocked in a system call (I/O or wait) in ControlReader (app.cpp:56) (threads 11)
- 1 x waiting for another thread to exit in ServeHello (app.cpp:136) (threads 15)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
