## Thread triage: 1 thread, 1 group, 0 idle
Your modules (frames marked `>`): fizzbuzz
- fizzbuzz: built Tue Sep 15 21:36:43 2015 (55F88F6B), C:\Users\amccarth\Documents\Visual Studio 2013\Projects\fizzbuzz\Debug\fizzbuzz.exe

### Event: Access violation (c0000005) on thread 0 (tid 2320)
- It tried to read address 00000000.
- The address is within the first 64 KB: a null pointer dereference (a field at that offset from a null pointer).
Stack at the exception (`.ecxr`), with the variables of your frames:
  > fizzbuzz+0x14d14
  > fizzbuzz+0x17c79
  > fizzbuzz+0x17e6d
    kernel32!BaseThreadInitThunk
    ntdll!__RtlUserThreadStart
    ntdll!_RtlUserThreadStart

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Limits of this summary
- No symbols for fizzbuzz: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
