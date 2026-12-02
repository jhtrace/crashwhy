## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:46:59 2026 (6B0F6A83), D:\a\mcp-windbg\mcp-windbg\out\x86\scenarios.exe

### Event: Stack overflow (c00000fd) on thread 44 (tid 18b8)
- The top 72 frames read are all scenarios!ParseNode: unbounded recursion. The stack goes deeper than the frames read.
Stack at the exception (`.ecxr`), with the variables of your frames:
  > scenarios!ParseNode  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:150)
        char * text = 0x000baea8 "[[[1]]]"
        int depth = 0n1975
        char [512] scratch = char [512] ""
  > scenarios!ParseNode  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:152)  x 71 (recursion)
        char * text = 0x000baea8 "[[[1]]]"
        int depth = 0n1974
        char [512] scratch = char [512] "["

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
