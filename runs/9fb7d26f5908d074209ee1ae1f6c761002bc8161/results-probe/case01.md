## Core triage: fabd, SIGSEGV, 22 threads
Fault address: 0x56187af6f000

### Most likely cause
- **SIGSEGV in another vendor's code** (`libvendor.so!vendor_checksum`, no debug info) reading 0x56187af6f000, called from your `PumpRing (app.cpp:167)`. The address came from `g_ring->data` (value 0x56187af6d960). That block now holds a different object: its first word is the vtable of `std::thread::_State_impl<std::thread::_Invoker<std::tuple<ServeRing()::{lambda()#3}> > >`. The memory was freed and reused, so `g_ring` is a dangling pointer. `ResetRing` (app.cpp:160) frees it and never clears `g_ring` afterwards. It is set in `MapRing` (app.cpp:151). Fix: set `g_ring` to NULL when it is freed, and stop users before freeing it.

Your modules (have debug info): fabd
Other vendors' modules (no debug info): libvendor.so

### Stack of thread 1 (LWP 2799), which got the signal
    #0  libvendor.so!vendor_checksum
  > #1  PumpRing (app.cpp:167)
    #2  libstdc++.so.6+0x477f4

### Other threads
- 16 x waiting on a condition variable in PoolWorker (app.cpp:40) (threads 2, 4-13, 15-17, 19, 21)
- 3 x sleeping in StatsPoller (app.cpp:47) (threads 14, 18, 20)
- 1 x waiting for another thread to exit in ServeRing (app.cpp:176) (threads 3)
- 1 x blocked in a system call (I/O or wait) in ControlReader (app.cpp:56) (threads 22)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
