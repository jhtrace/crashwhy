## Core triage: fabd, SIGSEGV, 22 threads
Fault address: 0x560160fbe6a0

### Most likely cause
- **Not a bug in your source:** `ComputeFee (app.cpp:347)` calls 0x560160fbe6a0 and the process jumped there, which is not a function. No function starts there, but `RateFor` starts at 0x5601613be6a0, one bit away (bit 22 of the call's offset): the call meant `RateFor`. The code in memory differs from the file: byte 3 of that call instruction is ff in the file and bf in memory (one bit). The program file is fine; the copy of the code in memory was changed (a memory error, or something writing over the code). Check the machine's RAM, and look for code that writes to /proc/self/mem or makes code pages writable.

Your modules (have debug info): fabd
Other vendors' modules (no debug info): libvendor.so

### Stack of thread 1 (LWP 2891), which got the signal
    #0  ?? (0x560160fbe6a0, no module)
  > #1  ComputeFee (app.cpp:347)
  > #2  operator() (app.cpp:371)
  > #3  lambda (invoke.h:61)
  > #4  lambda (invoke.h:96)
  > #5  lambda (std_thread.h:292)
  > #6  lambda (std_thread.h:299)
  > #7  lambda (std_thread.h:244)
    #8  libstdc++.so.6+0x477f4

### Other threads
- 16 x waiting on a condition variable in PoolWorker (app.cpp:40) (threads 3-18)
- 3 x sleeping in StatsPoller (app.cpp:47) (threads 19-21)
- 1 x waiting for another thread to exit in ScenarioBitFlip (app.cpp:373) (threads 2)
- 1 x blocked in a system call (I/O or wait) in ControlReader (app.cpp:56) (threads 22)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
