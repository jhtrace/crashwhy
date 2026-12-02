## Thread triage: 46 threads, 7 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:43:17 2026 (6B0F69A5), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Event: Heap corruption (c0000374) on thread 45 (tid 189c)
- The heap found its own data damaged during a call from scenarios+0x8887: a double free, a write past a block, or a write to freed memory. The damage may have been done earlier by other code; page heap (`gflags /p /enable <app>.exe /full`) stops the program at the bad write itself.
- The heap names the damaged block: 000001eecd040890 (HEAP_FAILURE_BUFFER_OVERRUN).
- The block before it starts at 000001eecd040850; a write past its end is the usual cause. Text found across the damaged header: "HELLO-FROM-PACKET-WRITER-THIS-PAYLOAD-IS-TOO-LONG-0m23456789ABCDEF".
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
- `7ff73dc5abf0`: holds a pointer into the block before the damaged one.
  - scenarios+0x8820: read
  - scenarios+0xcf60: write (thread 0 inside now)
  - scenarios+0xcf60 uses it, and thread 0 is inside it now: the likely writer past the end of that block.

### Threads worth a look, most suspicious first
1. 1 thread (0): sleeping
   - could release buffer 7ff73dc5abf0 that threads  wait for: it is inside code that takes or signals it (read from the code, see below)
      ntdll!NtDelayExecution
      ntdll!RtlDelayExecution
      KERNELBASE!SleepEx
    > scenarios+0xdaec
    > scenarios+0xeaef
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios+0x9db6 (30, 33, 36, 39, 42)
- 1 x waiting on a handle or event in scenarios+0x8f00 (44)
- 6 x sleeping in scenarios+0x8f5f (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios+0x89c0 (29, 32, 35, 38, 41)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.

### Next commands
- `.ecxr; kP` - the faulting thread 45's stack with parameter values
- `!cs -s 1eecd0402c0` - +cd0402c0 and its owner, thread 45
- `~0s; kP` - sleeping (thread 0), with parameter values
