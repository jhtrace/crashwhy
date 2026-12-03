## Core triage: fabd, SIGABRT, 23 threads

### Most likely cause
- **Busy wait that will not end:** thread 23 spins in `AcceptLoop (app.cpp:392)` waiting for `g_configReady` to change (it is 0 now), with no sleep or lock in the loop. Written by `InitConfig` (app.cpp:385). `InitConfig` can return without setting it (the path through app.cpp:384). `lambda in ServeAccept` (app.cpp:400) calls `InitConfig` with "port=8080".

- abort() was called on purpose by `WatchdogExpired (app.cpp:70)`: this dump is a stop on request (a watchdog or a health check), and the cause is in the other threads, above.

Your modules (have debug info): fabd
Other vendors' modules (no debug info): libvendor.so

### Stack of thread 1 (LWP 3231), which got the signal
    #0  libc.so.6!__pthread_kill_implementation
    #1  libc.so.6!__pthread_kill_internal
    #2  libc.so.6!__GI___pthread_kill
    #3  libc.so.6!__GI_raise
    #4  libc.so.6!__GI_abort
  > #5  WatchdogExpired (app.cpp:70)
  > #6  Watchdog (app.cpp:76)
    #7  libstdc++.so.6+0x477f4

### Threads worth a look
Thread 23 (LWP 3232): spinning on `g_configReady`
  > #0  AcceptLoop (app.cpp:392)
    #1  libstdc++.so.6+0x477f4

### Other threads
- 16 x waiting on a condition variable in PoolWorker (app.cpp:40) (threads 3, 5-6, 8-11, 13, 15-22)
- 3 x sleeping in StatsPoller (app.cpp:47) (threads 4, 7, 12)
- 1 x sleeping in main (app.cpp:544) (threads 2)
- 1 x blocked in a system call (I/O or wait) in ControlReader (app.cpp:56) (threads 14)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
