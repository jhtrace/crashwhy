## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:46:59 2026 (6B0F6A83), D:\a\mcp-windbg\mcp-windbg\out\x86\scenarios.exe

### Event: Heap corruption (c0000374) on thread 44 (tid ae8)
- The heap found its own data damaged during a call from scenarios!ReleaseBuffer: a double free, a write past a block, or a write to freed memory. The damage may have been done earlier by other code; page heap (`gflags /p /enable <app>.exe /full`) stops the program at the bad write itself.
- The heap names the damaged block: 014549a8 (HEAP_FAILURE_BLOCK_NOT_BUSY).
Stack at the exception (`.ecxr`), with the variables of your frames:
    ntdll!RtlReportFatalFailure
    ntdll!RtlReportCriticalFailure
    ntdll!RtlpReportHeapFailure
    ntdll!RtlpHpHeapHandleError
    ntdll!RtlpLogHeapFailure
    ntdll!RtlpFreeNTHeapInternal
    ntdll!RtlFreeHeap
  > scenarios!ReleaseBuffer  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:129)
        char * buffer = 0x014549b0 "--- memory read error at address 0x014549b0 ---"
  > scenarios!FlushCache  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:137)
        void * __formal = 0x00000000
        char * buffer = 0x014549b0 "--- memory read error at address 0x014549b0 ---"
    kernel32!BaseThreadInitThunk
    ntdll!__RtlUserThreadStart
    ntdll!_RtlUserThreadStart

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:62) (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:45) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:55) (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:343) (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Next commands
- `.ecxr; kP` - the faulting thread 44's stack with parameter values
