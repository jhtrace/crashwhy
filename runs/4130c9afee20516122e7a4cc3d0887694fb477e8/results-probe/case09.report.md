## Thread triage: 46 threads, 7 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 04:17:56 2026 (6B0F9BF4), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 04:17:59 2026 (6B0F9BF7), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Event: Heap corruption (c0000374) on thread 45 (tid fec)
- The heap found its own data damaged during a call from scenarios!FrameJanitor: a double free, a write past a block, or a write to freed memory. The damage may have been done earlier by other code; page heap (`gflags /p /enable <app>.exe /full`) stops the program at the bad write itself.
- The heap names the damaged block: 00000292f91308a0 (HEAP_FAILURE_BUFFER_OVERRUN).
- The block before it starts at 00000292f9130850; a write past its end is the usual cause. Text found across the damaged header: "FABRIKAM-CODEC-FRAME:SENSOR-0042-TEMPERATURE-READING-21.5C-OK-0000000000000i00000000".
Stack at the exception (`.ecxr`), with the variables of your frames:
    ntdll!RtlReportFatalFailure
    ntdll!RtlReportCriticalFailure
    ntdll!RtlpHeapHandleError
    ntdll!RtlpHpHeapHandleError
    ntdll!RtlpLogHeapFailure
    ntdll!RtlpAnalyzeHeapFailure
    ntdll!RtlpFreeHeap
    ntdll!RtlFreeHeap
  > scenarios!FrameJanitor  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:530)
        void * __formal = 0x00000000`00000000
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Who else touches it, from the code
- `scenarios!g_frame`: holds a pointer into the block before the damaged one.
  - scenarios!DecodeIncoming: read (thread 44 inside now)
  - scenarios!main: write (thread 0 inside now)
  - scenarios!DecodeIncoming reads it; thread 44 is inside it now.
- `scenarios!g_never`: the handle these threads wait on (kept in this variable); thread 44 is on it.
  - scenarios!DecodeIncoming: wait (thread 44 inside now)
  - scenarios!HandleFrame: wait
  - scenarios!StartBackground: write
  - scenarios!WaitForShutdown: wait (threads 30, 33, 36, 39, 42 inside now)
  - No function in your modules signals it through this variable.

### Threads worth a look, most suspicious first
1. 1 thread (44): waiting on a handle or event
   - runs code that uses scenarios!g_frame, the heap block just before the damaged one: the likely writer past its end (see below)
      ntdll!NtWaitForSingleObject
      KERNELBASE!WaitForSingleObjectEx
    > scenarios!DecodeIncoming  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:519)
    > scenarios!SensorReader  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:524)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:93) (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:76) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:86) (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:738) (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Next commands
- `.ecxr; kP` - the faulting thread 45's stack with parameter values
- `!cs -s 292f91302c0` - +f91302c0 and its owner, thread 45
- `~44s; kP` - waiting on a handle or event (thread 44), with parameter values
