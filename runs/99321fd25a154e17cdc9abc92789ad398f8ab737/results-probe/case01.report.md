## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 04:21:16 2026 (6B0F9CBC), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 04:21:19 2026 (6B0F9CBF), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- Use after free: thread 44 crashed using memory reached through `scenarios!g_userSession` in scenarios!TouchSession (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:598). scenarios!CloseSession frees what it points to (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:586) and leaves the pointer as it was; no thread is in it now. The crash happened later, in code that still trusted the pointer, so the bug is in the code that frees it: clear or replace the pointer when freeing, and make sure nothing still uses the object then.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Event: Access violation (c0000005) on thread 44 (tid 1cf8)
- It tried to read address ffffffffffffffff.
- Nothing readable was there when it crashed: memory already freed (use after free), a pointer never set, or a corrupted one.
Stack at the exception (`.ecxr`), with the variables of your frames:
  > scenarios!TouchSession  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:599)
        struct UserSession * g_userSession = 0x000002ac`e358cb70
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Who else touches it, from the code
- `scenarios!g_userSession`: it points to the object the faulting instruction read through (its vtable or a field); thread 44 is on it.
  - scenarios!CloseSession: free
  - scenarios!TouchSession: read (thread 44 inside now)
  - scenarios!main: write (thread 0 inside now)
  - scenarios!CloseSession frees what it points to and does not clear the pointer.
  - scenarios!main also stores to it.

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:93) (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:76) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:86) (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:738) (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Next commands
- `.ecxr; kP` - the faulting thread 44's stack with parameter values
