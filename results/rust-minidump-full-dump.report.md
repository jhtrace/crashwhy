## Thread triage: 4 threads, 2 groups, 4 idle
Your modules (frames marked `>`): hello_world
- hello_world: built Fri Feb 11 00:13:29 2022 (6205AA29), E:\hello-world\target\release\hello-world.exe

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Idle, collapsed
- 3 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-3)
- 1 x the break that took the dump (last event): ntdll!LdrpDoDebuggerBreak ... ntdll!LdrInitializeThunk (0)

### Limits of this summary
- No exception in this dump: the last event is a break on thread 0, which is usually just the thread or tool that wrote the dump. Treating it as a hang or snapshot dump.
