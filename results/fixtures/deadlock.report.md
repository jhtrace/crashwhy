## Thread triage: 41 threads, 7 groups, 28 idle
Your modules (frames marked `>`): thread_triage_demo
- thread_triage_demo: built Wed Dec  2 00:46:50 2026 (6B0F6A7A), D:\a\mcp-windbg\mcp-windbg\out\demo\thread-triage-demo.exe

### Deadlock
- thread 39 waits for thread_triage_demo!g_ledgerLock; thread 40 waits for thread_triage_demo!g_accountsLock; each is owned by the next thread in the cycle (39 -> 40 -> 39).

### Who else touches it, from the code
- `thread_triage_demo!g_cacheLock`: the SRW lock these threads wait for; threads 29-34 are on it.
  - thread_triage_demo!RefreshCache: acquire, release (thread 28 inside now)
  - thread_triage_demo!ReadCache: acquire, release (threads 29-34 inside now)
  - Thread 28 is inside a function that takes it and not waiting for it: the likely holder.
- `thread_triage_demo!g_ledgerLock`: the critical section these threads wait for; thread 39 is on it.
  - thread_triage_demo!TransferFunds: enter, leave (thread 39 inside now)
  - thread_triage_demo!AuditLedger: enter, leave (thread 40 inside now)
  - thread_triage_demo!wmain: init
  - Thread 40 is inside a function that takes it and not waiting for it: the likely holder.
- `thread_triage_demo!g_accountsLock`: the critical section these threads wait for; thread 40 is on it.
  - thread_triage_demo!TransferFunds: enter, leave (thread 39 inside now)
  - thread_triage_demo!AuditLedger: enter, leave (thread 40 inside now)
  - thread_triage_demo!wmain: init
  - Thread 39 is inside a function that takes it and not waiting for it: the likely holder.
- `thread_triage_demo!g_never`: the handle these threads wait on (kept in this variable); thread 28 is on it.
  - thread_triage_demo!RefreshCache: wait (thread 28 inside now)
  - thread_triage_demo!wmain: write
  - No function in your modules signals it through this variable.

### Threads worth a look, most suspicious first
1. 1 thread (39): waiting to enter a critical section
   - could release critical section thread_triage_demo!g_accountsLock that thread 40 waits for: it is inside code that takes or signals it (read from the code, see below)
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
   - could release critical section thread_triage_demo!g_ledgerLock that thread 39 waits for: it is inside code that takes or signals it (read from the code, see below)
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
3. 1 thread (28): waiting on a handle or event
   - could release SRW lock thread_triage_demo!g_cacheLock that threads 29-34 wait for: it is inside code that takes or signals it (read from the code, see below)
   - blocked with your code on the stack while other threads wait for an SRW lock: a candidate holder, if this code takes that lock
      ntdll!NtWaitForSingleObject
      KERNELBASE!WaitForSingleObjectEx
    > thread_triage_demo!RefreshCache  (D:\a\mcp-windbg\mcp-windbg\examples\thread-triage-demo.cpp:74)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
4. 6 threads (29-34): waiting for an SRW lock (owner not recorded)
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

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)
- 1 x the break that took the dump (last event): ntdll!NtGetContextThread ... dbgcore!TraceLoggingRegister_EventRegister_2U (0)

### Limits of this summary
- No exception in this dump: the last event is a break on thread 0, which is usually just the thread or tool that wrote the dump. Treating it as a hang or snapshot dump.

### Next commands
- `!cs -s 7ff70576d410` - thread_triage_demo!g_ledgerLock and its owner, thread 40
- `!cs -s 7ff70576d3e8` - thread_triage_demo!g_accountsLock and its owner, thread 39
- `~39s; kP` - waiting to enter a critical section (thread 39), with parameter values
- `~40s; kP` - waiting to enter a critical section (thread 40), with parameter values
- `~28s; kP` - waiting on a handle or event (thread 28), with parameter values
- `~29s; kP` - waiting for an SRW lock (owner not recorded) (thread 29), with parameter values
