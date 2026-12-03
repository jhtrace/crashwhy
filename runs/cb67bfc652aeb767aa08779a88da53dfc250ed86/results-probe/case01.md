## Core triage: fabd, SIGABRT, 2 threads

### Most likely cause
- **Lock copied by fork() while held:** thread 2 waits for `g_cfgLock`, owned by LWP 2658, which is older than this process (PID 2659) and is not in it. The lock was held by another thread of the parent when `SpawnHelper` (app.cpp:494) called fork(); the child has only the forking thread, so nobody will release it. Code that takes `g_cfgLock`: `ReadConfig` (app.cpp:486), `ReloadLoop` (app.cpp:477). Fix: in the child call only async-signal-safe functions until exec(), or do not fork while other threads may hold locks (pthread_atfork can take and release them around the fork).

- abort() was called on purpose by `WatchdogExpired (app.cpp:70)`: this dump is a stop on request (a watchdog or a health check), and the cause is in the other threads, above.

Your modules (have debug info): fabd
Other vendors' modules (no debug info): libvendor.so

### Stack of thread 1 (LWP 2660), which got the signal
    #0  libc.so.6!__pthread_kill_implementation
    #1  libc.so.6!__pthread_kill_internal
    #2  libc.so.6!__GI___pthread_kill
    #3  libc.so.6!__GI_raise
    #4  libc.so.6!__GI_abort
  > #5  WatchdogExpired (app.cpp:70)
  > #6  Watchdog (app.cpp:76)
    #7  libstdc++.so.6+0x477f4

### Threads worth a look
Thread 2 (LWP 2659): waits for `g_cfgLock`, owned by LWP 2658 that no longer exists
    #0  libc.so.6!futex_wait
    #1  libc.so.6!__GI___lll_lock_wait
    #2  libc.so.6!lll_mutex_lock_optimized
    #3  libc.so.6!___pthread_mutex_lock
  > #4  ReadConfig (app.cpp:486)
  > #5  SpawnHelper (app.cpp:498)
  > #6  ScenarioForkLock (app.cpp:510)
  > #7  main (app.cpp:539)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
