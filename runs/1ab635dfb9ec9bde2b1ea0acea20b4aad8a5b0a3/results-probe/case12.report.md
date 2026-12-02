## Thread triage: 46 threads, 7 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:22:54 2026 (6B0F64DE), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Event: Heap corruption (c0000374) on thread 45 (tid 824)
- The heap found its own data damaged during a call from scenarios!CacheJanitor: a double free, a write past a block, or a write to freed memory. The damage may have been done earlier by other code; page heap (`gflags /p /enable <app>.exe /full`) stops the program at the bad write itself.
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
- `scenarios!g_never`: the handle these threads wait on (kept in this variable); threads 30, 33, 36, 39, 42 are on it.
  - scenarios!HandleFrame: wait
  - scenarios!StartBackground: write
  - scenarios!WaitForShutdown: wait (threads 30, 33, 36, 39, 42 inside now)
  - No function in your modules signals it by this variable.

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:78) (30, 33, 36, 39, 42)
- 1 x waiting on a handle or event in scenarios!PacketWriter (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:477) (44)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:61) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:71) (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:582) (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Next commands
- `.ecxr; kP` - the faulting thread 45's stack with parameter values
- `!cs -s 221afcd02c0` - +afcd02c0 and its owner, thread 45
