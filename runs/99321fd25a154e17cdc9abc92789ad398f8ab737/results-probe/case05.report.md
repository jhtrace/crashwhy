## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 04:21:16 2026 (6B0F9CBC), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 04:21:19 2026 (6B0F9CBF), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe
Other products loaded into the process (not marked as yours; injected hooks such as antivirus are a known crash cause): shield

### Most likely cause
- The crash is inside shield (C:\Program Files\Contoso Shield\shield.dll), a module of another product loaded into your process, not your code. Your scenarios!OpenLog (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:539) called into it through its import of CreateFileW, and that import slot now points to shield+0x1000 instead of the DLL that exports it: the other product redirected (hooked) the call. Unless the arguments your code passed are wrong, report it to that product's vendor or exclude your process from it.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Event: Access violation (c0000005) on thread 44 (tid 1db8)
- It tried to read address 0000000000000000.
- The address is within the first 64 KB: a null pointer dereference (a field at that offset from a null pointer).
Stack at the exception (`.ecxr`), with the variables of your frames:
    ucrtbase!wcslen
    shield+0x1022
  > scenarios!OpenLog  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:539)
        void * f = 0x00000000`00000000
  > scenarios!LogWriter  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:546)
        void * __formal = 0x00000000`00000000
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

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
