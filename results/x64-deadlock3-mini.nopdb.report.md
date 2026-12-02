## Thread triage: 47 threads, 6 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:46:48 2026 (6B0F6A78), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Threads worth a look, most suspicious first
1. 3 threads (44-46): waiting to enter a critical section
   - thread 44 waits for critical section 7ff61ee3f608 (read from its stack; this dump does not record the owner)
   - thread 45 waits for critical section 7ff61ee3f630 (read from its stack; this dump does not record the owner)
   - thread 46 waits for critical section 7ff61ee3f5e0 (read from its stack; this dump does not record the owner)
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios+0x4214
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios+0x4476 (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios+0x3fcf (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios+0x3ba0 (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios+0x5543 (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.
- Threads wait on 3 different critical sections at once (7ff61ee3f608, 7ff61ee3f630, 7ff61ee3f5e0). That fits a lock-order deadlock, but this dump cannot show who owns them.

### Next commands
- `~44s; kP` - waiting to enter a critical section (thread 44), with parameter values
