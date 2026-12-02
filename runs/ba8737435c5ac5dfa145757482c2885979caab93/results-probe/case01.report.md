## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 05:10:54 2026 (6B0FA85E), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 05:10:57 2026 (6B0FA861), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- A loop that cannot end: thread 44 is running scenarios!CompactIndex (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:731) (4.1 s of CPU). Its loop counter is an 8-bit register (`inc r8b`), which wraps from 255 to 0, and the loop compares it with a wider bound (`cmp eax,ecx`): when the bound is 256 or more, the condition never fails. Make the counter as wide as the bound.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Threads worth a look, most suspicious first
1. 1 thread (44): running in your code, 4140 ms user CPU
    > scenarios!CompactIndex  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:732)
          int count = 0n300
          unsigned char i = 0x40 '@'
    > scenarios!IndexMaintenance  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:738)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:107) (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:90) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:100) (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:942) (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `~44s; kP` - running in your code (thread 44), with parameter values
