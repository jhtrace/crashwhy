## Thread triage: 48 threads, 7 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 04:21:16 2026 (6B0F9CBC), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 04:21:19 2026 (6B0F9CBF), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- Code ran in plugin.dll after it was unloaded: thread 44 crashed at <Unloaded_plugin.dll>+0x1330, called by a thread pool timer callback (CreateThreadpoolTimer / SetThreadpoolTimer). Something plugin.dll set up was still active when it was unloaded, and fired into the empty address range. The fix is in plugin.dll's shutdown (or in whoever unloads it): cancel and wait for that callback, timer or thread before the DLL is freed.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Event: Access violation (c0000005) on thread 44 (tid 2120)
- It tried to execute address 00007ffe1adc1330.
- That address is inside plugin.dll, which was loaded at 7ffe1adc0000-7ffe1adcd000 and has been unloaded: code still ran (or was called back) into a DLL after it was unloaded.
Stack at the exception (`.ecxr`), with the variables of your frames:
    <Unloaded_plugin.dll>+0x1330
    ntdll!TppTimerpExecuteCallback
    ntdll!TppWorkerThread
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Threads worth a look, most suspicious first
1. 3 threads (45-47): handling an exception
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
