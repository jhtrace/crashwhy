## Thread triage: 47 threads, 5 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:46:59 2026 (6B0F6A83), D:\a\mcp-windbg\mcp-windbg\out\x86\scenarios.exe

**Read this first:** This is a 32-bit process in a 64-bit dump (WOW64): the stacks below show only the 64-bit layer, not your 32-bit code, so grouping and lock analysis say little. Take the dump with a 32-bit tool instead: C:\Windows\SysWOW64\taskmgr.exe, or procdump without -64.

### Threads worth a look, most suspicious first
1. 1 thread (0): inside the loader (loader lock)
      wow64cpu!CpupSyscallStub
      wow64cpu!Thunk2ArgNSpNSpReloadState
      wow64cpu!BTCpuSimulate
      wow64!RunCpuSimulation
      wow64!Wow64LdrpInitialize
      ntdll!LdrpInitializeProcess
      ntdll!LdrpInitialize
      ntdll!LdrpInitializeInternal
      ntdll!LdrInitializeThunk

### Ordinary waits, one line each
- 9 x running in wow64cpu!CpupSyscallStub (28, 31, 34, 37, 40, 43-46)
- 5 x running in wow64cpu!CpupSyscallStub (29, 32, 35, 38, 41)
- 5 x running in wow64cpu!CpupSyscallStub (30, 33, 36, 39, 42)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!LdrInitializeThunk (1-27)

### Limits of this summary
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `~0s; kP` - inside the loader (loader lock) (thread 0), with parameter values
