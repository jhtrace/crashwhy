## Thread triage: 46 threads, 7 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:22:54 2026 (6B0F64DE), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Event: Heap corruption (c0000374) on thread 45 (tid 824)
- The heap found its own data damaged during a call from scenarios+0x8887: a double free, a write past a block, or a write to freed memory. The damage may have been done earlier by other code; page heap (`gflags /p /enable <app>.exe /full`) stops the program at the bad write itself.
Stack at the exception (`.ecxr`), with the variables of your frames:
    ntdll!RtlReportFatalFailure
    ntdll!RtlReportCriticalFailure
    ntdll!RtlpHeapHandleError
    ntdll!RtlpHpHeapHandleError
    ntdll!RtlpLogHeapFailure
    ntdll!RtlpAnalyzeHeapFailure
    ntdll!RtlpFreeHeap
    ntdll!RtlFreeHeap
  > scenarios+0x8887
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Who else touches it, from the code
- `scenarios+0x1aa60`: the handle these threads wait on (kept in this variable); threads 30, 33, 36, 39, 42 are on it.
  - scenarios+0x8cc0: wait
  - scenarios+0x9660: write
  - scenarios+0x9da0: wait (threads 30, 33, 36, 39, 42 inside now)
  - No function in your modules signals it by this variable.

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios+0x9db6 (30, 33, 36, 39, 42)
- 1 x waiting on a handle or event in scenarios+0x8f00 (44)
- 6 x sleeping in scenarios+0x8f5f (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios+0x89c0 (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios+0xdaec (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.

### Next commands
- `.ecxr; kP` - the faulting thread 45's stack with parameter values
- `!cs -s 221afcd02c0` - +afcd02c0 and its owner, thread 45
