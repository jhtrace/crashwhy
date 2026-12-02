## Thread triage: 47 threads, 6 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 05:04:30 2026 (6B0FA6DE), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 05:04:34 2026 (6B0FA6E2), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- A busy wait that never ends: threads 44, 45, 46 spin in scenarios+0xaf10 (4.0 s of CPU each), waiting for `scenarios+0x1cbc8` to change. Only scenarios+0x99a0 sets it, and no thread is in it now: it ran and returned without setting it (look for an early return or error path), or it never ran. Fix that path so it sets the flag or reports the failure, and wait on an event rather than spinning.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Who else touches it, from the code
- `scenarios+0x1cbc8`: the value threads 44, 45, 46 spin on, waiting for it to change; threads 44-46 are on it.
  - scenarios+0x99a0: write
  - scenarios+0xaf00: read
  - scenarios+0xaf12: read
  - scenarios+0xe410: read (thread 0 inside now)

### Threads worth a look, most suspicious first
1. 3 threads (44-46): running in your code, 3984 ms user CPU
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
