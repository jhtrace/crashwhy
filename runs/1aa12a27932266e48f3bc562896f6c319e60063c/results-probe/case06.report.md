## Thread triage: 48 threads, 8 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 02:03:44 2026 (6B0F7C80), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- A race on `scenarios!g_config`: thread 45 crashed using the null it read from `scenarios!g_config` in scenarios!HandleRequest (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:450); the null came from this variable, not from a parameter or a local. In the code, the store of 0 is in scenarios!ReloadConfig (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:433) and thread 44 is running it now. Nothing orders the store against the read, so the fix is where it is nulled: build the new value first and publish it in one step (or under a lock), then add a null check at the read.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Event: Access violation (c0000005) on thread 45 (tid db8)
- It tried to read address 0000000000000024.
- The address is within the first 64 KB: a null pointer dereference (a field at that offset from a null pointer).
Stack at the exception (`.ecxr`), with the variables of your frames:
  > scenarios!HandleRequest  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:451)
        int id = 0n2
  > scenarios!RequestLoop  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:458)
        void * __formal = 0x00000000`00000000
        int sink = 0n2001
        int id = 0n2
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Who else touches it, from the code
- `scenarios!g_config`: the pointer the faulting instruction read through; thread 45 is on it.
  - scenarios!HandleRequest: read (threads 45-47 inside now)
  - scenarios!ReloadConfig: read, write 0, write (thread 44 inside now)
  - scenarios!main: write (thread 0 inside now)
  - scenarios!ReloadConfig stores 0 (null) to it; thread 44 is inside it now. Another thread can null the pointer while this one reads it, with no lock between them: a race. The fix belongs where it is nulled, not only in a null check at the crash.
  - scenarios!main also stores to it.

### Threads worth a look, most suspicious first
1. 2 threads (46-47): handling an exception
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
          int id = 0n1992263624
    > scenarios!RequestLoop  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:458)
          void * __formal = 0x00000000`00000000
          int sink = 0n3003
          int id = 0n3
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
- `.ecxr; kP` - the faulting thread 45's stack with parameter values
- `~46s; kP` - handling an exception (thread 46), with parameter values
