## Thread triage: 41 threads, 7 groups, 28 idle
Your modules (frames marked `>`): thread_triage_demo
- thread_triage_demo: built Tue Dec  1 07:30:06 2026 (6B0E777E), D:\a\mcp-windbg\mcp-windbg\out\thread-triage-demo.exe

### Deadlock
- thread 39 waits for thread_triage_demo!g_ledgerLock; thread 40 waits for thread_triage_demo!g_accountsLock; each is owned by the next thread in the cycle (39 -> 40 -> 39).

### Threads worth a look, most suspicious first
1. 1 thread (39): waiting to enter a critical section
   - thread 39 owns critical section thread_triage_demo!g_accountsLock
   - thread 39 waits for thread_triage_demo!g_ledgerLock, owned by thread 40
   - thread 39 is part of the deadlock above
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > thread_triage_demo!TransferFunds  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:100)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
2. 1 thread (40): waiting to enter a critical section
   - thread 40 owns critical section thread_triage_demo!g_ledgerLock
   - thread 40 waits for thread_triage_demo!g_accountsLock, owned by thread 39
   - thread 40 is part of the deadlock above
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > thread_triage_demo!AuditLedger  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:110)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
3. 6 threads (29-34): waiting for an SRW lock (owner not recorded)
   - SRW locks do not record their owner. The holder is usually a thread that took the same lock in your code and is now blocked elsewhere; check the groups above that wait with your code on the stack.
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpAcquireSRWLockSharedContended
      ntdll!RtlAcquireSRWLockShared
    > thread_triage_demo!ReadCache  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:82)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
4. 1 thread (28): waiting on a handle or event
   - blocked with your code on the stack while other threads wait for an SRW lock: a candidate holder, if this code takes that lock
      ntdll!NtWaitForSingleObject
      KERNELBASE!WaitForSingleObjectEx
    > thread_triage_demo!RefreshCache  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:74)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
5. 4 threads (35-38): sleeping
      ntdll!NtDelayExecution
      ntdll!RtlDelayExecution
      KERNELBASE!SleepEx
    > thread_triage_demo!PollQueue  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:89)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)
- 1 x the break that took the dump (last event): ntdll!NtGetContextThread ... dbgcore!TraceLoggingRegister_EventRegister_2U (0)

### Limits of this summary
- No exception in this dump: the last event is a break on thread 0, which is usually just the thread or tool that wrote the dump. Treating it as a hang or snapshot dump.

### Next commands
- `!cs -s 7ff6cd41d3e8` - thread_triage_demo!g_accountsLock and its owner, thread 39
- `!cs -s 7ff6cd41d410` - thread_triage_demo!g_ledgerLock and its owner, thread 40
- `~39s; kP` - waiting to enter a critical section (thread 39), with parameter values
- `~40s; kP` - waiting to enter a critical section (thread 40), with parameter values
- `~29s; kP` - waiting for an SRW lock (owner not recorded) (thread 29), with parameter values
- `~28s; kP` - waiting on a handle or event (thread 28), with parameter values


---- session after triage
0:000> .  0  Id: 230c.2088 Suspend: 0 Teb: 000000cd`37016000 Unfrozen
      Start: thread_triage_demo!ILT+9420(wmainCRTStartup) (00007ff6`cd3734d1)
      Priority: 0  Priority class: 16384  Affinity: f
0:000> Line number information will be loaded
0:000> Line number information will not be loaded