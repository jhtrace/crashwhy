## Thread triage: 2 threads, 2 groups, 0 idle
Your modules (frames marked `>`): crashme
- crashme: built Wed Sep 29 21:52:59 2010 (4CA3B53B), D:\crashme\Debug\crashme.exe
Other products loaded into the process (not marked as yours; injected hooks such as antivirus are a known crash cause): sophos_detoured

### Event: Access violation (c0000005) on thread 0 (tid 664)
- It tried to write address 41414141.
- The address is a fill pattern (0x41 is 'A': the pointer was overwritten by text, as in a buffer overflow).
Stack at the exception (`.ecxr`), with the variables of your frames:
  > crashme+0xa6cd
  > crashme+0x83d8
  > crashme+0x821f
    kernel32!BaseThreadInitThunk
    ntdll!__RtlUserThreadStart
    ntdll!_RtlUserThreadStart

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Ordinary waits, one line each
- 1 x in a system call (ntdll!NtGetContextThread) in ntdll!NtGetContextThread (1)

### Limits of this summary
- No symbols for crashme: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
