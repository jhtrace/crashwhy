## Thread triage: 2 threads, 2 groups, 0 idle
Your modules (frames marked `>`): crashme1
- crashme1: built Wed Sep 29 23:54:19 2010 (4CA3D1AB), D:\crashme\Release\crashme1.exe
Other products loaded into the process (not marked as yours; injected hooks such as antivirus are a known crash cause): sophos_detoured

### Event: Access violation (c0000005) on thread 0 (tid 1b08)
- It tried to execute address 003df944.
- It jumped to an address that is not code (data or the stack), and DEP stopped it: a corrupted return address or function pointer, often from a buffer overrun on the stack.
Stack at the exception (`.ecxr`), with the variables of your frames:
    0x3df944
  > crashme1+0x10ae
    kernel32!BaseThreadInitThunk
    ntdll!__RtlUserThreadStart
    ntdll!_RtlUserThreadStart

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Ordinary waits, one line each
- 1 x in a system call (ntdll!NtGetContextThread) in ntdll!NtGetContextThread (1)

### Limits of this summary
- No symbols for crashme1: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
