## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:46:48 2026 (6B0F6A78), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Deadlock through locks and events, read from the code
- thread 0 waits for handle scenarios!g_workerDone, which thread 44 can release; thread 44 waits for SRW lock scenarios!g_configLock, which thread 0 can release (0 -> 44 -> 0).
- SRW lock holders and event setters are not recorded in a dump; they are read from which functions take the lock or set the event and which threads are inside those functions now.

### Who else touches it, from the code
- `scenarios!g_configLock`: the SRW lock these threads wait for; thread 44 is on it.
  - scenarios!ApplySettings: acquire, release (thread 0 inside now)
  - scenarios!ReloadWorker: acquire, release (thread 44 inside now)
  - Thread 0 is inside a function that takes it and not waiting for it: the likely holder.
- `scenarios!g_workerDone`: the handle these threads wait on (kept in this variable); thread 0 is on it.
  - scenarios!ApplySettings: wait (thread 0 inside now)
  - scenarios!ReloadWorker: signal (thread 44 inside now)
  - scenarios!main: write (thread 0 inside now)
  - scenarios!ReloadWorker signals it; thread 44 is inside it and would do so if it got that far.

### Threads worth a look, most suspicious first
1. 1 thread (0): waiting on a handle or event, 15 ms user CPU
   - could release SRW lock scenarios!g_configLock that thread 44 waits for: it is inside code that takes or signals it (read from the code, see below)
   - part of the wait cycle below
   - blocked with your code on the stack while other threads wait for an SRW lock: a candidate holder, if this code takes that lock
      ntdll!NtWaitForSingleObject
      KERNELBASE!WaitForSingleObjectEx
    > scenarios!ApplySettings  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:227)
    > scenarios!main  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:342)
          char ** argv = 0x00000201`2d25cec0
          class std::basic_string<char,std::char_traits<char>,std::allocator<char> > s = "hang"
          class std::vector<std::thread,std::allocator<std::thread> > workers = { size=0x0 }
    > scenarios!invoke_main  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:78)
    > scenarios!__scrt_common_main_seh  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:288)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
2. 1 thread (44): waiting for an SRW lock (owner not recorded)
   - could set handle scenarios!g_workerDone that thread 0 waits for: it is inside code that takes or signals it (read from the code, see below)
   - part of the wait cycle below
   - SRW locks do not record their owner. The holder is usually a thread that took the same lock in your code and is now blocked elsewhere; check the groups above that wait with your code on the stack.
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpAcquireSRWLockExclusiveContended
      ntdll!RtlAcquireSRWLockExclusive
    > scenarios!ReloadWorker  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:217)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:62) (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:45) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:55) (29, 32, 35, 38, 41)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `~0s; kP` - waiting on a handle or event (thread 0), with parameter values
- `~44s; kP` - waiting for an SRW lock (owner not recorded) (thread 44), with parameter values
