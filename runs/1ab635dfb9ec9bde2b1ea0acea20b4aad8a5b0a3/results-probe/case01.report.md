## Thread triage: 48 threads, 8 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:22:54 2026 (6B0F64DE), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Event: Access violation (c0000005) on thread 47 (tid 33c)
- It tried to read address 0000000000000024.
- The address is within the first 64 KB: a null pointer dereference (a field at that offset from a null pointer).
Stack at the exception (`.ecxr`), with the variables of your frames:
  > scenarios!HandleRequest  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:451)
        int id = 0n3
  > scenarios!RequestLoop  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:458)
        void * __formal = 0x00000000`00000000
        int sink = 0n3003
        int id = 0n3
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Threads worth a look, most suspicious first
1. 2 threads (45-46): handling an exception
      ntdll!NtDelayExecution
      ntdll!RtlDelayExecution
      KERNELBASE!SleepEx
      kernel32!WerpReportFault
      KERNELBASE!UnhandledExceptionFilter
      ntdll!RtlUserThreadStart$filt$0
      ntdll!_C_specific_handler
      ntdll!RtlpExecuteHandlerForException
      ntdll!RtlDispatchException
      ntdll!KiUserExceptionDispatch
    > scenarios!HandleRequest  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:451)
          int id = 0n1260357576
    > scenarios!RequestLoop  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:458)
          void * __formal = 0x00000000`00000000
          int sink = 0n4006
          int id = 0n4
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:78) (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:61) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:71) (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:582) (0)
- 1 x sleeping in scenarios!ReloadConfig (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:435) (44)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Next commands
- `.ecxr; kP` - the faulting thread 47's stack with parameter values
- `~45s; kP` - handling an exception (thread 45), with parameter values
