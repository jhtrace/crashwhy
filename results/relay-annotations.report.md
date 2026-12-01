## Thread triage: 1 thread, 1 group, 0 idle
Your modules (frames marked `>`): crashy, dyld, libc___1, libc__abi, libcache, libcommonCrypto, libcompiler_rt, libcopyfile, libcorecrypto, libdispatch, libdyld, libkeymgr and 28 more
- crashy: file version 0.0.0.0, built unavailable (00000000), /Users/ted/src/crashy
- dyld: file version 0.0.0.0, built unavailable (00000000), /usr/lib/dyld
- libc___1: file version 902.1.0.0, built Tue Sep 22 00:30:19 2020 (5F69459B), /usr/lib/libc++.1.dylib
- libc__abi: file version 902.0.0.0, built Tue Sep 22 00:30:26 2020 (5F6945A2), /usr/lib/libc++abi.dylib
- libcache: file version 83.0.0.0, built Tue Sep 22 00:28:30 2020 (5F69452E), /usr/lib/system/libcache.dylib

### Event: Unknown exception (00000000) on thread 0 (tid e272c)
Stack at the exception (`.ecxr`), with the variables of your frames:
  > libsystem_kernel+0x733a
  > libsystem_pthread+0x5e60
    0x3

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Limits of this summary
- No symbols for libsystem_kernel, libsystem_pthread: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- `!locks` is not available in this debugger; lock owners and deadlocks are not reported. Add the Microsoft symbol server to the symbol path.

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
