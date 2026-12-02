## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:46:48 2026 (6B0F6A78), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Event: Fail fast (__fastfail) (c0000409) on thread 44 (tid c54)
- Fail fast code 0x7 FAST_FAIL_FATAL_APP_EXIT: abort() or std::terminate (FATAL_APP_EXIT), not a buffer overrun.
- Unhandled C++ exception of type std::runtime_error (catchable as std::exception); its message is on the heap, which this dump does not hold.
Stack at the exception (`.ecxr`), with the variables of your frames:
    ucrtbase!abort
    ucrtbase!terminate
  > scenarios+0x72ba
    KERNELBASE!UnhandledExceptionFilter
    ntdll!RtlUserThreadStart$filt$0
    ntdll!_C_specific_handler
    ntdll!RtlpExecuteHandlerForException
    ntdll!RtlDispatchException
    ntdll!RtlRaiseException
    KERNELBASE!RaiseException
    VCRUNTIME140!_CxxThrowException
  > scenarios+0x3e99
  > scenarios+0x43d4
    kernel32!BaseThreadInitThunk
    ... 1 more frames

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios+0x4476 (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios+0x3fcf (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios+0x3ba0 (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios+0x52e6 (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.

### Next commands
- `.ecxr; kP` - the faulting thread 44's stack with parameter values
