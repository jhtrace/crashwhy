## Thread triage: 50 threads, 7 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 05:04:30 2026 (6B0FA6DE), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 05:04:34 2026 (6B0FA6E2), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Who else touches it, from the code
- `scenarios!g_statsLock`: the critical section these threads wait for; threads 45-49 are on it.
  - scenarios!ReadStats: enter, leave (threads 45-49 inside now)
  - scenarios!RecomputeStats: enter (thread 44 inside now)
  - scenarios!main: init (thread 0 inside now)
  - scenarios!RecomputeStats takes it and never releases it in the same function: it returns holding the lock, unless another function releases it.
  - Thread 44 is inside a function that takes it and not waiting for it: the likely holder.

### Threads worth a look, most suspicious first
1. 1 thread (44): running in your code, 5546 ms user CPU
   - running in your code while other threads wait for a critical section whose owner this dump cannot show: a candidate owner
   - could release critical section scenarios!g_statsLock that threads 45-49 wait for: it is inside code that takes or signals it (read from the code, see below)
    > scenarios!RecomputeStats  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:301)
          void * __formal = 0x00000000`00000000
          unsigned int64 x = 0x4c19d6b8`25954cf7
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
2. 5 threads (45-49): waiting to enter a critical section
   - threads 45-49 wait for critical section scenarios!g_statsLock (read from its stack; this dump does not record the owner)
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios!ReadStats  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:309)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:107) (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:90) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:100) (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:942) (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `~44s; kP` - running in your code (thread 44), with parameter values
- `~45s; kP` - waiting to enter a critical section (thread 45), with parameter values
