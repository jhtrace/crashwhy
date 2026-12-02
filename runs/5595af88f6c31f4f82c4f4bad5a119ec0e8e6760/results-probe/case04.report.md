## Thread triage: 48 threads, 6 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 02:13:57 2026 (6B0F7EE5), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- An orphaned lock: threads 44, 45, 46, 47 wait for critical section `scenarios+0x1aab8`, but no live thread runs code that takes it. scenarios+0x90b0 takes it and never releases it, so whoever ran that returned holding it. Look for a return or exception path that skips the release (use a scoped lock guard).
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Who else touches it, from the code
- `scenarios+0x1aab8`: the critical section these threads wait for; threads 44-47 are on it.
  - scenarios+0x8e60: enter, call (threads 44-47 inside now)
  - scenarios+0x90b0: enter
  - scenarios+0xcf60: call (thread 0 inside now)
  - scenarios+0x90b0 takes it and never releases it in the same function: it returns holding the lock, unless another function releases it.
  - No live thread is inside a function that takes it, other than its waiters: the holder most likely ran scenarios+0x90b0 and exited or returned without releasing it (an orphaned lock).

### Threads worth a look, most suspicious first
1. 4 threads (44-47): waiting to enter a critical section
   - threads 44-47 wait for critical section 7ff64b0caab8 (read from its stack; this dump does not record the owner)
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios+0x8e7c
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios+0x9db6 (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios+0x8f5f (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios+0x89c0 (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios+0xd340 (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `~44s; kP` - waiting to enter a critical section (thread 44), with parameter values
