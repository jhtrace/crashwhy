## Thread triage: 41 threads, 7 groups, 28 idle
Your modules (frames marked `>`): thread_triage_demo
- thread_triage_demo: built Tue Dec  1 07:00:27 2026 (6B0E708B), D:\a\mcp-windbg\mcp-windbg\out\thread-triage-demo.exe

### Most likely cause
- A deadlock: thread 39 in thread_triage_demo+0x747e waits for critical section thread_triage_demo+ad410, owned by thread 40; thread 40 in thread_triage_demo+0x74de waits for critical section thread_triage_demo+ad3e8, owned by thread 39. Each waits for the next, so none can move. Check the order these functions take the locks in.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Deadlock
- thread 39 waits for thread_triage_demo+ad410; thread 40 waits for thread_triage_demo+ad3e8; each is owned by the next thread in the cycle (39 -> 40 -> 39).

### Threads worth a look, most suspicious first
1. 1 thread (39): waiting to enter a critical section
   - thread 39 owns critical section thread_triage_demo+ad3e8
   - thread 39 waits for thread_triage_demo+ad410, owned by thread 40
   - thread 39 is part of the deadlock above
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > thread_triage_demo+0x747e
2. 1 thread (40): waiting to enter a critical section
   - thread 40 owns critical section thread_triage_demo+ad410
   - thread 40 waits for thread_triage_demo+ad3e8, owned by thread 39
   - thread 40 is part of the deadlock above
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > thread_triage_demo+0x74de
3. 6 threads (29-34): waiting for an SRW lock (owner not recorded)
   - SRW locks do not record their owner. The holder is usually a thread that took the same lock in your code and is now blocked elsewhere; check the groups above that wait with your code on the stack.
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpAcquireSRWLockSharedContended
      ntdll!RtlAcquireSRWLockShared
    > thread_triage_demo+0x7401
4. 1 thread (28): waiting on a handle or event
   - blocked with your code on the stack while other threads wait for an SRW lock: a candidate holder, if this code takes that lock
      ntdll!NtWaitForSingleObject
      KERNELBASE!WaitForSingleObjectEx
    > thread_triage_demo+0x73b8

### Ordinary waits, one line each
- 4 x sleeping in thread_triage_demo+0x7434 (35-38)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)
- 1 x the break that took the dump (last event): ntdll!NtGetContextThread ... dbgcore!TraceLoggingRegister_EventRegister_2U (0)

### Limits of this summary
- No symbols for thread_triage_demo: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- No exception in this dump: the last event is a break on thread 0, which is usually just the thread or tool that wrote the dump. Treating it as a hang or snapshot dump.

### Next commands
- `!cs -s 7ff71c02d410` - thread_triage_demo+ad410 and its owner, thread 40
- `!cs -s 7ff71c02d3e8` - thread_triage_demo+ad3e8 and its owner, thread 39
- `~39s; kP` - waiting to enter a critical section (thread 39), with parameter values
- `~40s; kP` - waiting to enter a critical section (thread 40), with parameter values
- `~29s; kP` - waiting for an SRW lock (owner not recorded) (thread 29), with parameter values
- `~28s; kP` - waiting on a handle or event (thread 28), with parameter values
