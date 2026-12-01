## Thread triage: 40 threads, 6 groups, 27 idle
Your modules (frames marked `>`): thread_triage_demo
- thread_triage_demo: built Tue Dec  1 07:30:06 2026 (6B0E777E), D:\a\mcp-windbg\mcp-windbg\out\thread-triage-demo.exe

### Event: Access violation (c0000005) on thread 39 (tid 24d4)
Stack at the exception (`.ecxr`), with the variables of your frames:
  > thread_triage_demo!strlen  (minkernel\crts\ucrt\src\appcrt\string\amd64\strlen.asm:64)
  > thread_triage_demo!ParseRecord  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:124)
        struct Record * record = 0x00000000`00000000
  > thread_triage_demo!ImportRecords  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:132)
        void * __formal = 0x00000000`00000000
        struct Record * missing = 0x00000000`00000000
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Threads worth a look, most suspicious first
1. 6 threads (29-34): waiting for an SRW lock (owner not recorded)
   - SRW locks do not record their owner. The holder is usually a thread that took the same lock in your code and is now blocked elsewhere; check the groups above that wait with your code on the stack.
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpAcquireSRWLockSharedContended
      ntdll!RtlAcquireSRWLockShared
    > thread_triage_demo!ReadCache  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:82)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
2. 1 thread (28): waiting on a handle or event
   - blocked with your code on the stack while other threads wait for an SRW lock: a candidate holder, if this code takes that lock
      ntdll!NtWaitForSingleObject
      KERNELBASE!WaitForSingleObjectEx
    > thread_triage_demo!RefreshCache  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:74)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
3. 4 threads (35-38): sleeping
      ntdll!NtDelayExecution
      ntdll!RtlDelayExecution
      KERNELBASE!SleepEx
    > thread_triage_demo!PollQueue  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:89)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
4. 1 thread (0): sleeping
      ntdll!NtDelayExecution
      ntdll!RtlDelayExecution
      KERNELBASE!SleepEx
    > thread_triage_demo!wmain  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:181)
    > thread_triage_demo!invoke_main  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:90)
    > thread_triage_demo!__scrt_common_main_seh  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:288)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Next commands
- `.ecxr; kP` - the faulting thread 39's stack with parameter values
- `~29s; kP` - waiting for an SRW lock (owner not recorded) (thread 29), with parameter values
- `~28s; kP` - waiting on a handle or event (thread 28), with parameter values


---- session after triage
0:039> . 39  Id: 1a44.24d4 Suspend: 0 Teb: 000000f7`f5196000 Unfrozen
      Start: thread_triage_demo!ImportRecords (00007ff6`cd377540)
      Priority: 0  Priority class: 16384  Affinity: f
0:039> Line number information will be loaded
0:039> Line number information will not be loaded