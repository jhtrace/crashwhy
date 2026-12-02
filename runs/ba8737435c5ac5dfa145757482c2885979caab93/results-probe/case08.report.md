## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 05:10:54 2026 (6B0FA85E), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 05:10:57 2026 (6B0FA861), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- A deadlock through locks and events: thread 0 in scenarios+0xa960 waits in WaitForThreadpoolWorkCallbacks for the pool's running callbacks to finish, and thread 44 is running one; thread 44 in scenarios+0x9ebc waits for critical section `scenarios+0x1dce0`, which thread 0 can release. Each waits for the next, so none can move. Do not wait for thread pool callbacks while holding a lock a callback takes: release it first, or have the callback not take it. (read from the code: a dump does not record SRW lock holders or who would set an event).
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Deadlock through locks and events, read from the code
- thread 0 waits for work callback WaitForThreadpoolWorkCallbacks, which thread 44 can release; thread 44 waits for critical section scenarios+0x1dce0, which thread 0 can release (0 -> 44 -> 0).
- SRW lock holders and event setters are not recorded in a dump; they are read from which functions take the lock or set the event and which threads are inside those functions now.

### Who else touches it, from the code
- `scenarios+0x1dce0`: the critical section these threads wait for; thread 44 is on it.
  - scenarios+0x9ea0: enter, call (thread 44 inside now)
  - scenarios+0xa940: enter, call (thread 0 inside now)
  - scenarios+0xe410: read, call (thread 0 inside now)
  - Thread 0 is inside a function that takes it and not waiting for it: the likely holder.
- `scenarios+0x1dd08`: the handle these threads wait on (kept in this variable); thread 0 is on it.
  - scenarios+0xa940: wait, call (thread 0 inside now)
  - scenarios+0xe410: write (thread 0 inside now)
  - scenarios+0xa940 passes it to a call; no thread is inside that function now.

### Threads worth a look, most suspicious first
1. 1 thread (0): waiting on a handle or event, 15 ms user CPU
   - could release critical section scenarios+0x1dce0 that thread 44 waits for: it is inside code that takes or signals it (read from the code, see below)
   - part of the wait cycle below
      ntdll!NtWaitForAlertByThreadId
      ntdll!TppBarrierAdjust
      ntdll!TppWorkWait
      ntdll!TpWaitForWork
    > scenarios+0xa960
    > scenarios+0xf4bd
    > scenarios+0x1084f
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
2. 1 thread (44): waiting to enter a critical section
   - part of the wait cycle below
   - thread 44 waits for critical section 7ff6e6fadce0 (read from its stack; this dump does not record the owner)
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios+0x9ebc
      ntdll!TppWorkpExecuteCallback
      ntdll!TppWorkerThread
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios+0xaf46 (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios+0x9d7f (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios+0x9440 (29, 32, 35, 38, 41)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `~0s; kP` - waiting on a handle or event (thread 0), with parameter values
- `~44s; kP` - waiting to enter a critical section (thread 44), with parameter values
