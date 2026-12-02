## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:46:59 2026 (6B0F6A83), D:\a\mcp-windbg\mcp-windbg\out\x86\scenarios.exe

### Event: Access violation (c0000005) on thread 44 (tid 1e08)
- It tried to execute address 00000000.
- The instruction pointer is 0: a call through a null function pointer or a null object's virtual function. The caller is the next frame.
Stack at the exception (`.ecxr`), with the variables of your frames:
    0x0
  > scenarios!Dispatch  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:185)
        struct Callbacks * callbacks = 0x000bd4d0
        int code = 0n3
  > scenarios!NetworkReader  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:191)
        void * __formal = 0x00000000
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
