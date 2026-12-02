## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:46:48 2026 (6B0F6A78), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Deadlock through locks and events, read from the code
- thread 0 waits for handle scenarios+0xf588, which thread 44 can release; thread 44 waits for SRW lock scenarios+0xf580, which thread 0 can release (0 -> 44 -> 0).
- SRW lock holders and event setters are not recorded in a dump; they are read from which functions take the lock or set the event and which threads are inside those functions now.

### Who else touches it, from the code
- `scenarios+0xf580`: the SRW lock these threads wait for; thread 44 is on it.
  - scenarios+0x3a90: acquire, call (thread 0 inside now)
  - scenarios+0x4130: acquire, call (thread 44 inside now)
  - Thread 0 is inside a function that takes it and not waiting for it: the likely holder.
- `scenarios+0xf588`: the handle these threads wait on (kept in this variable); thread 0 is on it.
  - scenarios+0x3a90: wait (thread 0 inside now)
  - scenarios+0x4130: call (thread 44 inside now)
  - scenarios+0x4ff0: write (thread 0 inside now)
  - scenarios+0x4130 passes it to a call; thread 44 is inside it and would do so if it got that far.

### Threads worth a look, most suspicious first
1. 1 thread (0): waiting on a handle or event, 15 ms user CPU
   - could release SRW lock scenarios+0xf580 that thread 44 waits for: it is inside code that takes or signals it (read from the code, see below)
   - part of the wait cycle below
   - blocked with your code on the stack while other threads wait for an SRW lock: a candidate holder, if this code takes that lock
      ntdll!NtWaitForSingleObject
      KERNELBASE!WaitForSingleObjectEx
    > scenarios+0x3ae6
    > scenarios+0x532c
    > scenarios+0x654f
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
2. 1 thread (44): waiting for an SRW lock (owner not recorded)
   - could set handle scenarios+0xf588 that thread 0 waits for: it is inside code that takes or signals it (read from the code, see below)
   - part of the wait cycle below
   - SRW locks do not record their owner. The holder is usually a thread that took the same lock in your code and is now blocked elsewhere; check the groups above that wait with your code on the stack.
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpAcquireSRWLockExclusiveContended
      ntdll!RtlAcquireSRWLockExclusive
    > scenarios+0x4141
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios+0x4476 (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios+0x3fcf (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios+0x3ba0 (29, 32, 35, 38, 41)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `~0s; kP` - waiting on a handle or event (thread 0), with parameter values
- `~44s; kP` - waiting for an SRW lock (owner not recorded) (thread 44), with parameter values
