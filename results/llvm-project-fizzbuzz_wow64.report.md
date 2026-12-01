## Thread triage: 1 thread, 1 group, 1 idle
Your modules (frames marked `>`): fizzbuzz
- fizzbuzz: built Wed Feb 24 00:09:30 2016 (56CCF4BA), D:\src\llvm\llvm\tools\lldb\packages\Python\lldbsuite\test\functionalities\postmortem\wow64_minidump\fizzbuzz.exe

**Read this first:** This is a 32-bit process in a 64-bit dump (WOW64): the stacks below show only the 64-bit layer, not your 32-bit code, so grouping and lock analysis say little. Take the dump with a 32-bit tool instead: C:\Windows\SysWOW64\taskmgr.exe, or procdump without -64.

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Idle, collapsed
- 1 x the break that took the dump (last event): wow64cpu!CpupSyscallStub ... ntdll!LdrInitializeThunk (0)

### Limits of this summary
- No exception in this dump: the last event is a break on thread 0, which is usually just the thread or tool that wrote the dump. Treating it as a hang or snapshot dump.
