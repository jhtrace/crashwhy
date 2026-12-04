## Core triage: fabd, SIGSEGV, 22 threads
Fault address: 0x7f28eab68160

### Most likely cause
- **Call into code that is gone:** `RunTimers (app.cpp:296)` called 0x7f28eab68160, which is in no loaded module. The address was read from `g_timers[1].fn`; the pointers stored next to it (0x7f28eab69000) point to unmapped memory too, so the entry came from a library that has been unloaded. Code that uses `g_timers`: `RegisterTimer` (app.cpp:272), `RunTimers` (app.cpp:290), `UnregisterTimer` (app.cpp:283). `UnloadPlugins` (app.cpp:318) calls dlclose(): the library is unloaded while an entry that points into it is still registered. Remove the entry (unregister) before dlclose(), from the library's shutdown code.

Your modules (have debug info): fabd
Other vendors' modules (no debug info): libvendor.so

### Stack of thread 1 (LWP 3022), which got the signal
    #0  ?? (0x7f28eab68160, no module)
  > #1  RunTimers (app.cpp:296)
  > #2  operator() (app.cpp:328)
  > #3  lambda (invoke.h:61)
  > #4  lambda (invoke.h:96)
  > #5  lambda (std_thread.h:292)
  > #6  lambda (std_thread.h:299)
  > #7  lambda (std_thread.h:244)
    #8  libstdc++.so.6+0x477f4

### Other threads
- 16 x waiting on a condition variable in PoolWorker (app.cpp:40) (threads 2-5, 7, 9-10, 12-14, 16-21)
- 3 x sleeping in StatsPoller (app.cpp:47) (threads 6, 8, 22)
- 1 x blocked in a system call (I/O or wait) in ControlReader (app.cpp:56) (threads 11)
- 1 x sleeping in ServePlugins (app.cpp:334) (threads 15)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
