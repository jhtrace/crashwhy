## Thread triage: 46 threads, 7 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 04:07:22 2026 (6B0F997A), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 04:07:25 2026 (6B0F997D), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Event: Access violation (c0000005) on thread 44 (tid 1da8)
- It tried to execute address 00007ffddac51330.
- It jumped to an address that is not code (data or the stack), and DEP stopped it: a corrupted return address or function pointer, often from a buffer overrun on the stack.
Stack at the exception (`.ecxr`), with the variables of your frames:
    <Unloaded_plugin.dll>+0x1330
    ntdll!TppTimerpExecuteCallback
    ntdll!TppWorkerThread
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Threads worth a look, most suspicious first
1. 1 thread (45): handling an exception
      ntdll!NtDelayExecution
      ntdll!RtlDelayExecution
      KERNELBASE!SleepEx
      kernel32!WerpReportFault
      KERNELBASE!UnhandledExceptionFilter
      ntdll!TppWorkerpInnerExceptionFilter
      ntdll!TppWorkerThread$filt$5
      ntdll!_C_specific_handler
      ntdll!_GSHandlerCheck_SEH
      ntdll!RtlpExecuteHandlerForException
      ntdll!RtlDispatchException
      ntdll!KiUserExceptionDispatch
      <Unloaded_plugin.dll>+0x1330
      ntdll!TppTimerpExecuteCallback
      ... 3 more frames

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:93) (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:76) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:86) (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:738) (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Next commands
- `.ecxr; kP` - the faulting thread 44's stack with parameter values
- `~45s; kP` - handling an exception (thread 45), with parameter values
