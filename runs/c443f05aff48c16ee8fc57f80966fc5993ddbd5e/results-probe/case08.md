## Core triage: fabd, SIGABRT, 25 threads

### Most likely cause
- **Lock owner is gone:** threads 3, 5, 8 wait for `g_dbLock`, owned by LWP 2951, which no longer exists: that thread exited (or was cancelled) while holding it. `SaveRecord` can return without unlocking it (the path through app.cpp:411). Code that takes it: `FlushDb` (app.cpp:419), `SaveRecord` (app.cpp:410).

- abort() was called on purpose by `WatchdogExpired (app.cpp:70)`: this dump is a stop on request (a watchdog or a health check), and the cause is in the other threads, above.

Your modules (have debug info): fabd
Other vendors' modules (no debug info): libvendor.so

### Stack of thread 1 (LWP 2950), which got the signal
    #0  libc.so.6!__pthread_kill_implementation
    #1  libc.so.6!__pthread_kill_internal
    #2  libc.so.6!__GI___pthread_kill
    #3  libc.so.6!__GI_raise
    #4  libc.so.6!__GI_abort
  > #5  WatchdogExpired (app.cpp:70)
  > #6  Watchdog (app.cpp:76)
    #7  libstdc++.so.6+0x477f4

### Threads worth a look
Thread 3 (LWP 2952): waits for `g_dbLock`, owned by LWP 2951 that no longer exists
    #0  libc.so.6!futex_wait
    #1  libc.so.6!__GI___lll_lock_wait
    #2  libc.so.6!lll_mutex_lock_optimized
    #3  libc.so.6!___pthread_mutex_lock
  > #4  FlushDb (app.cpp:419)
    #5  libstdc++.so.6+0x477f4
Thread 5 (LWP 2953): waits for `g_dbLock`, owned by LWP 2951 that no longer exists
    #0  libc.so.6!futex_wait
    #1  libc.so.6!__GI___lll_lock_wait
    #2  libc.so.6!lll_mutex_lock_optimized
    #3  libc.so.6!___pthread_mutex_lock
  > #4  FlushDb (app.cpp:419)
    #5  libstdc++.so.6+0x477f4
Thread 8 (LWP 2954): waits for `g_dbLock`, owned by LWP 2951 that no longer exists
    #0  libc.so.6!futex_wait
    #1  libc.so.6!__GI___lll_lock_wait
    #2  libc.so.6!lll_mutex_lock_optimized
    #3  libc.so.6!___pthread_mutex_lock
  > #4  FlushDb (app.cpp:419)
    #5  libstdc++.so.6+0x477f4

### Other threads
- 16 x waiting on a condition variable in PoolWorker (app.cpp:40) (threads 2, 4, 6-7, 9-16, 19-21, 23)
- 3 x sleeping in StatsPoller (app.cpp:47) (threads 17, 22, 24)
- 1 x sleeping in main (app.cpp:544) (threads 18)
- 1 x blocked in a system call (I/O or wait) in ControlReader (app.cpp:56) (threads 25)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
