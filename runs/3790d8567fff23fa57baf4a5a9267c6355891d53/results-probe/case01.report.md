## Thread triage: 46 threads, 7 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:43:17 2026 (6B0F69A5), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Event: Heap corruption (c0000374) on thread 45 (tid 189c)
- The heap found its own data damaged during a call from scenarios!CacheJanitor: a double free, a write past a block, or a write to freed memory. The damage may have been done earlier by other code; page heap (`gflags /p /enable <app>.exe /full`) stops the program at the bad write itself.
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
  > scenarios!CacheJanitor  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:483)
        void * __formal = 0x00000000`00000000
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Who else touches it, from the code
- `scenarios!g_packet`: holds a pointer into the block before the damaged one.
  - scenarios!BuildPacket: read
  - scenarios!main: write (thread 0 inside now)
  - scenarios!main uses it, and thread 0 is inside it now: the likely writer past the end of that block.

### Threads worth a look, most suspicious first
1. 1 thread (0): sleeping
   - could release buffer scenarios!g_packet that threads  wait for: it is inside code that takes or signals it (read from the code, see below)
      ntdll!NtDelayExecution
      ntdll!RtlDelayExecution
      KERNELBASE!SleepEx
    > scenarios!main  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:582)
    > scenarios!invoke_main  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:78)
    > scenarios!__scrt_common_main_seh  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:288)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:78) (30, 33, 36, 39, 42)
- 1 x waiting on a handle or event in scenarios!PacketWriter (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:477) (44)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:61) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:71) (29, 32, 35, 38, 41)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Next commands
- `.ecxr; kP` - the faulting thread 45's stack with parameter values
- `!cs -s 1eecd0402c0` - +cd0402c0 and its owner, thread 45
- `~0s; kP` - sleeping (thread 0), with parameter values
