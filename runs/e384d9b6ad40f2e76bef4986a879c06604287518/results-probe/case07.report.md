## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 05:04:30 2026 (6B0FA6DE), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 05:04:34 2026 (6B0FA6E2), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- A value your code writes as data was followed as a pointer: thread 44 crashed on 0x454e4f44 ("DONE" as text), which it took from `scenarios!g_poolHead`. scenarios!FinishOrder stores exactly that value (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:653), right after calling scenarios!ReleaseOrder, which writes `scenarios!g_poolHead`. That is a write to an object after it was handed back: while an object is free, the pool keeps its free-list link in it, and the next allocation followed the value you wrote. Fix scenarios!FinishOrder: finish with the object before releasing it.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Event: Access violation (c0000005) on thread 44 (tid 1cbc)
- It tried to read address 00000000454e4f44.
- That is the value of `o` in scenarios!AcquireOrder.
- Nothing readable was there when it crashed: memory already freed (use after free), a pointer never set, or a corrupted one.
Stack at the exception (`.ecxr`), with the variables of your frames:
  > scenarios!AcquireOrder  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:636)
        struct Order * o = 0x00000000`454e4f44
  > scenarios!OrderIntake  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:670)
        void * __formal = 0x00000000`00000000
        unsigned int64 id = 0x7d1
        struct Order * o = 0x00000000`00000000
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Who else touches it, from the code
- `scenarios!g_poolHead`: the pointer the faulting instruction read through; thread 44 is on it.
  - scenarios!AcquireOrder: read, write (thread 44 inside now)
  - scenarios!ReleaseOrder: read, write
  - scenarios!AcquireOrder also stores to it.
  - scenarios!ReleaseOrder also stores to it.

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:107) (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:90) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:100) (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:942) (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Next commands
- `.ecxr; kP` - the faulting thread 44's stack with parameter values
