## Thread triage: 1 thread, 1 group, 0 idle
Your modules (frames marked `>`): DemoCrash1
- DemoCrash1: built Fri May  2 16:44:00 2025 (6814F650), C:\Users\vm\source\repos\DemoCrash1\x64\Release\DemoCrash1.exe

### Event: Access violation (c0000005) on thread 0 (tid 251c)
Stack at the exception (`.ecxr`), with the variables of your frames:
  > DemoCrash1
  > DemoCrash1
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle.

### Limits of this summary
- No symbols for DemoCrash1: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values


---- session after triage
0:000> .  0  Id: 1bb0.251c Suspend: 0 Teb: 00000008`7f9a9000 Unfrozen
      Start: DemoCrash1+0x57a0 (00007ff7`001357a0)
      Priority: 0  Priority class: 32  Affinity: ff
0:000> Line number information will be loaded
0:000> Line number information will not be loaded