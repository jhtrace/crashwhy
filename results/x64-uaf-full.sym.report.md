## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:46:48 2026 (6B0F6A78), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Event: Access violation (c0000005) on thread 44 (tid 2358)
- It tried to read address 000001be5cad0000.
- That is the value of `session` in scenarios!NotifyClosed.
- Nothing readable was there when it crashed: memory already freed (use after free), a pointer never set, or a corrupted one.
Stack at the exception (`.ecxr`), with the variables of your frames:
  > scenarios!NotifyClosed  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:109)
        struct Session * session = 0x000001be`5cad0000
  > scenarios!ExpireSessions  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:123)
        void * __formal = 0x00000000`00000000
        void * memory = 0x000001be`5cad0000
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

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
