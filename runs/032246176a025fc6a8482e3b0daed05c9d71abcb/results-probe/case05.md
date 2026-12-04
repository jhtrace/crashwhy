## Core triage: fabd, SIGABRT, 28 threads

### Most likely cause
- **Deadlock:** thread 24 holds `g_statsLock` and waits for `g_routeLock` in `PublishStats (app.cpp:201)`; thread 26 holds `g_routeLock` and waits for `g_statsLock` in `UpdateRoutes (app.cpp:191)`. The locks are taken in opposite orders: take them in one fixed order everywhere.

- abort() was called on purpose by `WatchdogExpired (app.cpp:70)`: this dump is a stop on request (a watchdog or a health check), and the cause is in the other threads, above.

Your modules (have debug info): fabd
Other vendors' modules (no debug info): libvendor.so

### Stack of thread 1 (LWP 2842), which got the signal
    #0  libc.so.6!__pthread_kill_implementation
    #1  libc.so.6!__pthread_kill_internal
    #2  libc.so.6!__GI___pthread_kill
    #3  libc.so.6!__GI_raise
    #4  libc.so.6!__GI_abort
  > #5  WatchdogExpired (app.cpp:70)
  > #6  Watchdog (app.cpp:76)
    #7  libstdc++.so.6+0x477f4

### Threads worth a look
Thread 6 (LWP 2846): waits for `g_statsLock`, held by deadlocked thread 24
    #0  libc.so.6!futex_wait
    #1  libc.so.6!__GI___lll_lock_wait
    #2  libc.so.6!lll_mutex_lock_optimized
    #3  libc.so.6!___pthread_mutex_lock
  > #4  __gthread_mutex_lock (gthr-default.h:749)
  > #5  std::mutex::lock (std_mutex.h:113)
  > #6  std::lock_guard<std::mutex>::lock_guard (std_mutex.h:249)
  > #7  ReadStats (app.cpp:208)
    ... 3 more
Thread 24 (LWP 2844): deadlock: holds `g_statsLock`, waits for `g_routeLock`
    #0  libc.so.6!futex_wait
    #1  libc.so.6!__GI___lll_lock_wait
    #2  libc.so.6!lll_mutex_lock_optimized
    #3  libc.so.6!___pthread_mutex_lock
  > #4  PublishStats (app.cpp:201)
    #5  libstdc++.so.6+0x477f4
Thread 25 (LWP 2848): waits for `g_statsLock`, held by deadlocked thread 24
    #0  libc.so.6!futex_wait
    #1  libc.so.6!__GI___lll_lock_wait
    #2  libc.so.6!lll_mutex_lock_optimized
    #3  libc.so.6!___pthread_mutex_lock
  > #4  __gthread_mutex_lock (gthr-default.h:749)
  > #5  std::mutex::lock (std_mutex.h:113)
  > #6  std::lock_guard<std::mutex>::lock_guard (std_mutex.h:249)
  > #7  ReadStats (app.cpp:208)
    ... 3 more
Thread 26 (LWP 2843): deadlock: holds `g_routeLock`, waits for `g_statsLock`
    #0  libc.so.6!futex_wait
    #1  libc.so.6!__GI___lll_lock_wait
    #2  libc.so.6!lll_mutex_lock_optimized
    #3  libc.so.6!___pthread_mutex_lock
  > #4  __gthread_mutex_lock (gthr-default.h:749)
  > #5  std::mutex::lock (std_mutex.h:113)
  > #6  std::lock_guard<std::mutex>::lock_guard (std_mutex.h:249)
  > #7  UpdateRoutes (app.cpp:191)
    ... 3 more
Thread 27 (LWP 2847): waits for `g_statsLock`, held by deadlocked thread 24
    #0  libc.so.6!futex_wait
    #1  libc.so.6!__GI___lll_lock_wait
    #2  libc.so.6!lll_mutex_lock_optimized
    #3  libc.so.6!___pthread_mutex_lock
  > #4  __gthread_mutex_lock (gthr-default.h:749)
  > #5  std::mutex::lock (std_mutex.h:113)
  > #6  std::lock_guard<std::mutex>::lock_guard (std_mutex.h:249)
  > #7  ReadStats (app.cpp:208)
    ... 3 more
Thread 28 (LWP 2849): waits for `g_statsLock`, held by deadlocked thread 24
    #0  libc.so.6!futex_wait
    #1  libc.so.6!__GI___lll_lock_wait
    #2  libc.so.6!lll_mutex_lock_optimized
    #3  libc.so.6!___pthread_mutex_lock
  > #4  __gthread_mutex_lock (gthr-default.h:749)
  > #5  std::mutex::lock (std_mutex.h:113)
  > #6  std::lock_guard<std::mutex>::lock_guard (std_mutex.h:249)
  > #7  ReadStats (app.cpp:208)
    ... 3 more

### Other threads
- 16 x waiting on a condition variable in PoolWorker (app.cpp:40) (threads 2-3, 5, 7-12, 14-20)
- 3 x sleeping in StatsPoller (app.cpp:47) (threads 13, 21-22)
- 1 x sleeping in main (app.cpp:544) (threads 4)
- 1 x blocked in a system call (I/O or wait) in ControlReader (app.cpp:56) (threads 23)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
