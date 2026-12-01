## Thread triage: 5 threads, 4 groups, 2 idle
Your modules (frames marked `>`): sentry, sentry_example
- sentry: built Mon Oct 21 20:37:57 2024 (6716BBA5), D:\Sentry\Native\sentry-native\cmake-build-debug\sentry.dll
- sentry_example: built Mon Oct 21 20:35:01 2024 (6716BAF5), D:\Sentry\Native\sentry-native\cmake-build-debug\sentry_example.exe
Other products loaded into the process (not marked as yours; injected hooks such as antivirus are a known crash cause): atcuf64, bdhkm64

### Event: Access violation (c0000005) on thread 0 (tid 32c4)
- It tried to write address 0000000000000020.
- The address is within the first 64 KB: a null pointer dereference (a field at that offset from a null pointer).
Stack at the exception (`.ecxr`), with the variables of your frames:
    VCRUNTIME140D!memset
  > sentry_example+0x17fd
    0x64

### Threads worth a look, most suspicious first
1. 1 thread (3): waiting on a condition variable
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlSleepConditionVariableCS
      KERNELBASE!SleepConditionVariableCS
    > sentry+0x2f920
      0x5bf130
      0x5bab50

### Ordinary waits, one line each
- 1 x in a system call (ntdll!NtGetContextThread) in ntdll!NtGetContextThread (4)

### Idle, collapsed
- 2 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-2)

### Limits of this summary
- No symbols for sentry, sentry_example: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
- `~3s; kP` - waiting on a condition variable (thread 3), with parameter values
