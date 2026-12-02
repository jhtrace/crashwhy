## Thread triage: 46 threads, 7 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 04:26:20 2026 (6B0F9DEC), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 04:26:23 2026 (6B0F9DEF), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- A heap overrun in another module: scenarios!DecodeIncoming passes `scenarios!g_frame` (a 64-byte block), the heap block just before the damaged one, to codec!Codec_DecodeFrame (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:517), and passes 64 (0x40) as argument 4, the block's exact size; thread 44 is in it now. If that argument is the buffer's capacity, as it looks, codec wrote past the capacity it was told: the bug is in that module, not in your call. Check the function's documented contract, and compare the text across the damaged header (above) with what that module writes.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Event: Heap corruption (c0000374) on thread 45 (tid 1d88)
- The heap found its own data damaged during a call from scenarios!FrameJanitor: a double free, a write past a block, or a write to freed memory. The damage may have been done earlier by other code; page heap (`gflags /p /enable <app>.exe /full`) stops the program at the bad write itself.
- The heap names the damaged block: 000001ac0d5708a0 (HEAP_FAILURE_BUFFER_OVERRUN).
- The block before it starts at 000001ac0d570850; a write past its end is the usual cause. Text found across the damaged header: "FABRIKAM-CODEC-FRAME:SENSOR-0042-TEMPERATURE-READING-21.5C-OK-0000000000000 ... 00000000".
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
  - scenarios!DecodeIncoming: call Codec_DecodeFrame (thread 44 inside now)
  - scenarios!main: write (thread 0 inside now)
  - scenarios!DecodeIncoming passes it to Codec_DecodeFrame; thread 44 is inside it now: the likely write past the end of that block.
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
- `!cs -s 1ac0d5702c0` - +d5702c0 and its owner, thread 45
- `~44s; kP` - waiting on a handle or event (thread 44), with parameter values
