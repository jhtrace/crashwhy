## Thread triage: 307 threads, 6 groups, 183 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:46:48 2026 (6B0F6A78), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Threads worth a look, most suspicious first
1. 3 threads (304-306): waiting to enter a critical section
   - thread 304 waits for critical section 7ff61ee3f608 (read from its stack; this dump does not record the owner)
   - thread 305 waits for critical section 7ff61ee3f630 (read from its stack; this dump does not record the owner)
   - thread 306 waits for critical section 7ff61ee3f5e0 (read from its stack; this dump does not record the owner)
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios+0x4214
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 40 x waiting on a handle or event in scenarios+0x4476 (186, 189, 192, 195, 198, 201, 204, 207, 210, 213, 216, 219, 222, 225, 228, 231, 234, 237, 240, 243, 246, 249, 252, 255, 258, 261, 264, 267, 270, 273, 276, 279, 282, 285, 288, 291, 294, 297, 300, 303)
- 40 x sleeping in scenarios+0x3fcf (184, 187, 190, 193, 196, 199, 202, 205, 208, 211, 214, 217, 220, 223, 226, 229, 232, 235, 238, 241, 244, 247, 250, 253, 256, 259, 262, 265, 268, 271, 274, 277, 280, 283, 286, 289, 292, 295, 298, 301)
- 40 x waiting for I/O completion in scenarios+0x3ba0 (185, 188, 191, 194, 197, 200, 203, 206, 209, 212, 215, 218, 221, 224, 227, 230, 233, 236, 239, 242, 245, 248, 251, 254, 257, 260, 263, 266, 269, 272, 275, 278, 281, 284, 287, 290, 293, 296, 299, 302)
- 1 x sleeping in scenarios+0x5543 (0)

### Idle, collapsed
- 183 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-183)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.
- Threads wait on 3 different critical sections at once (7ff61ee3f608, 7ff61ee3f630, 7ff61ee3f5e0). That fits a lock-order deadlock, but this dump cannot show who owns them.

### Next commands
- `~304s; kP` - waiting to enter a critical section (thread 304), with parameter values
