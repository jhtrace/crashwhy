## Thread triage: 40 threads, 6 groups, 27 idle
Your modules (frames marked `>`): thread_triage_demo
- thread_triage_demo: built Wed Dec  2 00:46:50 2026 (6B0F6A7A), D:\a\mcp-windbg\mcp-windbg\out\demo\thread-triage-demo.exe

### Event: Access violation (c0000005) on thread 39 (tid 15d0)
- It tried to read address 0000000000000004.
- The address is within the first 64 KB: a null pointer dereference (a field at that offset from a null pointer).
Stack at the exception (`.ecxr`), with the variables of your frames:
  > thread_triage_demo!strlen  (minkernel\crts\ucrt\src\appcrt\string\amd64\strlen.asm:64)
  > thread_triage_demo!ParseRecord  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:124)
        struct Record * record = 0x00000000`00000000
  > thread_triage_demo!ImportRecords  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:132)
        void * __formal = 0x00000000`00000000
        struct Record * missing = 0x00000000`00000000
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Who else touches it, from the code
- `thread_triage_demo!g_cacheLock`: the SRW lock these threads wait for; threads 29-34 are on it.
  - thread_triage_demo!RefreshCache: acquire, release (thread 28 inside now)
  - thread_triage_demo!ReadCache: acquire, release (threads 29-34 inside now)
  - Thread 28 is inside a function that takes it and not waiting for it: the likely holder.
- `thread_triage_demo!g_never`: the handle these threads wait on (kept in this variable); thread 28 is on it.
  - thread_triage_demo!RefreshCache: wait (thread 28 inside now)
  - thread_triage_demo!wmain: write (thread 0 inside now)
  - No function in your modules signals it through this variable.

### Threads worth a look, most suspicious first
1. 1 thread (28): waiting on a handle or event
   - could release SRW lock thread_triage_demo!g_cacheLock that threads 29-34 wait for: it is inside code that takes or signals it (read from the code, see below)
   - blocked with your code on the stack while other threads wait for an SRW lock: a candidate holder, if this code takes that lock
      ntdll!NtWaitForSingleObject
      KERNELBASE!WaitForSingleObjectEx
    > thread_triage_demo!RefreshCache  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:74)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
2. 6 threads (29-34): waiting for an SRW lock (owner not recorded)
   - SRW locks do not record their owner. The holder is usually a thread that took the same lock in your code and is now blocked elsewhere; check the groups above that wait with your code on the stack.
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpAcquireSRWLockSharedContended
      ntdll!RtlAcquireSRWLockShared
    > thread_triage_demo!ReadCache  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:82)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 4 x sleeping in thread_triage_demo!PollQueue (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:89) (35-38)
- 1 x sleeping in thread_triage_demo!wmain (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:181) (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Next commands
- `.ecxr; kP` - the faulting thread 39's stack with parameter values
- `~28s; kP` - waiting on a handle or event (thread 28), with parameter values
- `~29s; kP` - waiting for an SRW lock (owner not recorded) (thread 29), with parameter values
