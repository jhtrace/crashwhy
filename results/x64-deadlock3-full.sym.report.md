## Thread triage: 47 threads, 8 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:46:48 2026 (6B0F6A78), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Deadlock
- thread 44 waits for scenarios!g_locks+28; thread 45 waits for scenarios!g_locks+50; thread 46 waits for scenarios!g_locks; each is owned by the next thread in the cycle (44 -> 45 -> 46 -> 44).

### Threads worth a look, most suspicious first
1. 1 thread (44): waiting to enter a critical section
   - thread 44 owns critical section scenarios!g_locks
   - thread 44 waits for scenarios!g_locks+28, owned by thread 45
   - thread 44 is part of the deadlock above
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios!Stage  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:274)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
2. 1 thread (45): waiting to enter a critical section
   - thread 45 owns critical section scenarios!g_locks+28
   - thread 45 waits for scenarios!g_locks+50, owned by thread 46
   - thread 45 is part of the deadlock above
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios!Stage  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:274)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
3. 1 thread (46): waiting to enter a critical section
   - thread 46 owns critical section scenarios!g_locks+50
   - thread 46 waits for scenarios!g_locks, owned by thread 44
   - thread 46 is part of the deadlock above
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios!Stage  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:274)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:62) (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:45) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:55) (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:343) (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.

### Next commands
- `!cs -s 7ff61ee3f630` - scenarios!g_locks+50 and its owner, thread 46
- `!cs -s 7ff61ee3f5e0` - scenarios!g_locks and its owner, thread 44
- `!cs -s 7ff61ee3f608` - scenarios!g_locks+28 and its owner, thread 45
- `~44s; kP` - waiting to enter a critical section (thread 44), with parameter values
- `~45s; kP` - waiting to enter a critical section (thread 45), with parameter values
- `~46s; kP` - waiting to enter a critical section (thread 46), with parameter values
