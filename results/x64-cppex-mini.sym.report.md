## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:46:48 2026 (6B0F6A78), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Event: Fail fast (__fastfail) (c0000409) on thread 44 (tid c54)
- Fail fast code 0x7 FAST_FAIL_FATAL_APP_EXIT: abort() or std::terminate (FATAL_APP_EXIT), not a buffer overrun.
- Unhandled C++ exception of type std::runtime_error (catchable as std::exception); its message is on the heap, which this dump does not hold.
Stack at the exception (`.ecxr`), with the variables of your frames:
    ucrtbase!abort
    ucrtbase!terminate
  > scenarios!__scrt_unhandled_exception_filter  (F:\1\s\src\vctools\crt\vcstartup\src\utility\utility_desktop.cpp:93)
        struct _EXCEPTION_POINTERS * pointers = 0x00000043`a5afeb80
    KERNELBASE!UnhandledExceptionFilter
    ntdll!RtlUserThreadStart$filt$0
    ntdll!_C_specific_handler
    ntdll!RtlpExecuteHandlerForException
    ntdll!RtlDispatchException
    ntdll!RtlRaiseException
    KERNELBASE!RaiseException
    VCRUNTIME140!_CxxThrowException
  > scenarios!LoadConfig  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:165)
        char * path = 0x00007ff6`1ee3cfb0 "C:\no-such-dir\app.ini"
  > scenarios!StartupTask  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:173)
        void * __formal = 0x00000000`00000000
        class std::basic_string<char,std::char_traits<char>,std::allocator<char> > config = ""
    kernel32!BaseThreadInitThunk
    ... 1 more frames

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
