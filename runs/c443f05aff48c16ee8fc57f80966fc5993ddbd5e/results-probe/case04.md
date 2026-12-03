## Core triage: fabd, SIGABRT, 22 threads

### Most likely cause
- **Self deadlock in a signal handler:** thread 4 waits for `g_logLock`, which it already holds. A signal arrived while `LogWrite (app.cpp:233)` held it, and the handler `OnReload` (installed in `main` (app.cpp:249)) called `LogWrite (app.cpp:229)`, which takes the same lock again. Locks (and malloc, printf, ...) are not async-signal-safe: in the handler only set a flag (or write to a pipe) and do the work outside it.

- abort() was called on purpose by `WatchdogExpired (app.cpp:70)`: this dump is a stop on request (a watchdog or a health check), and the cause is in the other threads, above.

Your modules (have debug info): fabd
Other vendors' modules (no debug info): libvendor.so

### Stack of thread 1 (LWP 2791), which got the signal
    #0  libc.so.6!__pthread_kill_implementation
    #1  libc.so.6!__pthread_kill_internal
    #2  libc.so.6!__GI___pthread_kill
    #3  libc.so.6!__GI_raise
    #4  libc.so.6!__GI_abort
  > #5  WatchdogExpired (app.cpp:70)
  > #6  Watchdog (app.cpp:76)
    #7  libstdc++.so.6+0x477f4

### Threads worth a look
Thread 4 (LWP 2770): waits for `g_logLock`, which it holds itself
    #0  libc.so.6!futex_wait
    #1  libc.so.6!__GI___lll_lock_wait
    #2  libc.so.6!lll_mutex_lock_optimized
    #3  libc.so.6!___pthread_mutex_lock
  > #4  LogWrite (app.cpp:229)
    #5  <signal handler called>
    #6  libc.so.6!__GI___clock_nanosleep
    #7  libc.so.6!__GI___nanosleep
    ... 4 more

### Other threads
- 16 x waiting on a condition variable in PoolWorker (app.cpp:40) (threads 2-3, 5-6, 8-12, 14-15, 17-21)
- 3 x sleeping in StatsPoller (app.cpp:47) (threads 7, 13, 22)
- 1 x blocked in a system call (I/O or wait) in ControlReader (app.cpp:56) (threads 16)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
