## Thread triage: 1 thread, 1 group, 0 idle
Your modules (frames marked `>`): sigsegv
- sigsegv: built Fri Dec  7 21:17:57 2018 (5C0AE385), C:\temp\sigsegv.exe

### Event: Access violation (c0000005) on thread 0 (tid 2a6c)
- It tried to write address 0000000000000000.
- The address is within the first 64 KB: a null pointer dereference (a field at that offset from a null pointer).
Stack at the exception (`.ecxr`), with the variables of your frames:
  > sigsegv+0x10d9
  > sigsegv+0x3010
    0xa
    0x40091eb8`60000000
  > sigsegv+0x3060

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Limits of this summary
- No symbols for sigsegv: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
