## Thread triage: 2 threads, 2 groups, 0 idle
Your modules (frames marked `>`): test_app
- test_app: built Wed Feb 14 19:13:48 2007 (45D35F6C), c:\test_app.exe

### Event: Access violation (c0000005) on thread 0 (tid bf4)
- It tried to write address 00000045.
- The address is within the first 64 KB: a null pointer dereference (a field at that offset from a null pointer).
Stack at the exception (`.ecxr`), with the variables of your frames:
  > test_app+0x429e

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Ordinary waits, one line each
- 1 x running in ntdll!KiFastSystemCallRet (1)

### Limits of this summary
- No symbols for test_app: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
