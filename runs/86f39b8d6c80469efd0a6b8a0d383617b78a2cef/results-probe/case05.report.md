## Thread triage: 47 threads, 7 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 04:59:03 2026 (6B0FA597), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 04:59:07 2026 (6B0FA59B), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Threads worth a look, most suspicious first
1. 2 threads (44-45): running in your code, 4218 ms user CPU
    > scenarios+0xaf12
    > scenarios+0x9e89
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
2. 1 thread (46): running in your code, 4218 ms user CPU
    > scenarios+0xaf19
    > scenarios+0x9e89
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios+0xaf46 (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios+0x9d7f (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios+0x9440 (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios+0xf386 (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `~44s; kP` - running in your code (thread 44), with parameter values
- `~46s; kP` - running in your code (thread 46), with parameter values
