## Thread triage: 4 threads, 3 groups, 2 idle

### Event: Access violation (c0000005) on thread 0 (tid 664)
- It tried to write address 00000045.
- The address is within the first 64 KB: a null pointer dereference (a field at that offset from a null pointer).
Stack at the exception (`.ecxr`), with the variables of your frames:
    crash+0x2a3d
    crash+0x28d0

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Ordinary waits, one line each
- 1 x in a system call (ntdll!NtGetContextThread) in ntdll!NtGetContextThread (3)

### Idle, collapsed
- 2 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-2)

### Limits of this summary
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
