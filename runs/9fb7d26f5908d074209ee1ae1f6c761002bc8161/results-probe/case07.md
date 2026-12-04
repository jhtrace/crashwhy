## Core triage: fabd, SIGSEGV, 22 threads
Fault address: 0x4

### Most likely cause
- **Null pointer:** SIGSEGV reading 0x4 in `HandleRequest (app.cpp:455)`. `HandleRequest` reads `g_session`, which is NULL now. It is cleared by `CloseSession` (app.cpp:442) (called by `OnDisconnect` (app.cpp:449)), and set by `main` (app.cpp:461). The clear ran while code that still uses it was in flight: check `g_session` before use, or (better) stop the users before clearing it.

Your modules (have debug info): fabd
Other vendors' modules (no debug info): libvendor.so

### Stack of thread 1 (LWP 3032), which got the signal
    #0  libc.so.6!__strlen_evex
  > #1  HandleRequest (app.cpp:455)
    #2  libstdc++.so.6+0x477f4

### Other threads
- 16 x waiting on a condition variable in PoolWorker (app.cpp:40) (threads 2-3, 5-7, 9-16, 18, 20-21)
- 3 x sleeping in StatsPoller (app.cpp:47) (threads 8, 17, 22)
- 1 x waiting for another thread to exit in ServeSessions (app.cpp:466) (threads 4)
- 1 x blocked in a system call (I/O or wait) in ControlReader (app.cpp:56) (threads 19)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
