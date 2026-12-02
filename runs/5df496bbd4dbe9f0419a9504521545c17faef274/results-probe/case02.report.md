## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 04:56:45 2026 (6B0FA50D), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 04:56:48 2026 (6B0FA510), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Event: Access violation (c0000005) on thread 44 (tid 1580)
- It tried to execute address 00007ff74c6d9ef0.
- It jumped to an address that is not code (data or the stack), and DEP stopped it: a corrupted return address or function pointer, often from a buffer overrun on the stack.
Stack at the exception (`.ecxr`), with the variables of your frames:
    0x00007ff7`4c6d9ef0
  > scenarios!ComputeTax  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:750)
        int amount = 0n1000
  > scenarios!Billing  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:758)
        void * __formal = 0x00000000`00000000
        int i = 0n0
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:107) (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:90) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:100) (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:942) (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Next commands
- `.ecxr; kP` - the faulting thread 44's stack with parameter values
