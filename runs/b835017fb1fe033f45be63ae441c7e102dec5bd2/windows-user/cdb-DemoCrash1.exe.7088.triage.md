## Thread triage: 1 thread, 1 group, 0 idle
Your modules (frames marked `>`): DemoCrash1
- DemoCrash1: built Fri May  2 16:44:00 2025 (6814F650), C:\Users\vm\source\repos\DemoCrash1\x64\Release\DemoCrash1.exe

### Event: Access violation (c0000005) on thread 0 (tid 251c)
- It tried to write address 0000000000000000.
- The address is within the first 64 KB: a null pointer dereference (a field at that offset from a null pointer).
Stack at the exception (`.ecxr`), with the variables of your frames:
  > DemoCrash1+0x1ee4
  > DemoCrash1+0x5730
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Limits of this summary
- No symbols for DemoCrash1: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
