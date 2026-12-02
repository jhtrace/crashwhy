## Thread triage: 48 threads, 6 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 01:48:23 2026 (6B0F78E7), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- Thread pool starvation: every thread of this pool (4 threads) is blocked inside a task: the loop at scenarios+0x94bc calls each task through a pointer (`call qword ptr [rax+10h]`), and each of them waits at scenarios+0xac8e, below that call, instead of back in the loop waiting for new work. No worker is free, so if what the tasks wait for is queued to this same pool, it can never start (thread pool starvation). Thread 0 waits at the same place (scenarios+0xac8e), likely for a result from this pool.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Threads worth a look, most suspicious first
1. 4 threads (44-47): waiting on a condition variable
   - every thread of this pool (4 threads) is blocked inside a task: the loop at scenarios+0x94bc calls each task through a pointer (`call qword ptr [rax+10h]`), and each of them waits at scenarios+0xac8e, below that call, instead of back in the loop waiting for new work. No worker is free, so if what the tasks wait for is queued to this same pool, it can never start (thread pool starvation). Thread 0 waits at the same place (scenarios+0xac8e), likely for a result from this pool.
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlSleepConditionVariableSRW
      KERNELBASE!SleepConditionVariableSRW
      msvcp140!_Primitive_wait_for
      msvcp140!_Primitive_wait
      msvcp140!_Cnd_wait
    > scenarios+0xac8e
    > scenarios+0x9278
    > scenarios+0xa204
    > scenarios+0x94bc
    > scenarios+0x803c
    > scenarios+0x5b69
    > scenarios+0x4da3
      ucrtbase!thread_start<unsigned int (__cdecl*)(void *),1>
      ... 2 more frames
2. 1 thread (0): waiting on a condition variable
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlSleepConditionVariableSRW
      KERNELBASE!SleepConditionVariableSRW
      msvcp140!_Primitive_wait_for
      msvcp140!_Primitive_wait
      msvcp140!_Cnd_wait
    > scenarios+0xac8e
    > scenarios+0xc767
    > scenarios+0xd848
    > scenarios+0xeaef
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios+0x9db6 (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios+0x8f5f (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios+0x89c0 (29, 32, 35, 38, 41)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `~44s; kP` - waiting on a condition variable (thread 44), with parameter values
- `~0s; kP` - waiting on a condition variable (thread 0), with parameter values
