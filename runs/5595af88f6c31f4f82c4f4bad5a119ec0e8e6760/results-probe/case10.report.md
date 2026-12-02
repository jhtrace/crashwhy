## Thread triage: 48 threads, 8 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 02:13:57 2026 (6B0F7EE5), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- A race on `scenarios+0x1abe0`: thread 46 crashed using the null it read from `scenarios+0x1abe0`; the null came from this variable, not from a parameter or a local. In the code, the store of 0 is in scenarios+0x9100 and thread 44 is running it now. Nothing orders the store against the read, so the fix is where it is nulled: build the new value first and publish it in one step (or under a lock), then add a null check at the read.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Event: Access violation (c0000005) on thread 46 (tid f98)
- It tried to read address 0000000000000024.
- The address is within the first 64 KB: a null pointer dereference (a field at that offset from a null pointer).
Stack at the exception (`.ecxr`), with the variables of your frames:
  > scenarios+0x8d27
  > scenarios+0x9357
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Who else touches it, from the code
- `scenarios+0x1abe0`: the pointer the faulting instruction read through; thread 46 is on it.
  - scenarios+0x8d20: read
  - scenarios+0x9100: read, write 0, write (thread 44 inside now)
  - scenarios+0xcf60: write (thread 0 inside now)
  - scenarios+0x9100 stores 0 (null) to it; thread 44 is inside it now. Another thread can null the pointer while this one reads it, with no lock between them: a race. The fix belongs where it is nulled, not only in a null check at the crash.
  - scenarios+0xcf60 also stores to it.

### Threads worth a look, most suspicious first
1. 2 threads (45, 47): handling an exception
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
    > scenarios+0x8d27
    > scenarios+0x9357
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios+0x9db6 (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios+0x8f5f (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios+0x89c0 (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios+0xd9ec (0)
- 1 x sleeping in scenarios+0x912e (44)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.

### Next commands
- `.ecxr; kP` - the faulting thread 46's stack with parameter values
- `~45s; kP` - handling an exception (thread 45), with parameter values
