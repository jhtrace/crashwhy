## Thread triage: 307 threads, 8 groups, 183 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:46:48 2026 (6B0F6A78), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Deadlock
- thread 304 waits for scenarios!g_locks+28; thread 305 waits for scenarios!g_locks+50; thread 306 waits for scenarios!g_locks; each is owned by the next thread in the cycle (304 -> 305 -> 306 -> 304).

### Threads worth a look, most suspicious first
1. 1 thread (304): waiting to enter a critical section
   - thread 304 owns critical section scenarios!g_locks
   - thread 304 waits for scenarios!g_locks+28, owned by thread 305
   - thread 304 is part of the deadlock above
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios!Stage  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:274)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
2. 1 thread (305): waiting to enter a critical section
   - thread 305 owns critical section scenarios!g_locks+28
   - thread 305 waits for scenarios!g_locks+50, owned by thread 306
   - thread 305 is part of the deadlock above
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios!Stage  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:274)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
3. 1 thread (306): waiting to enter a critical section
   - thread 306 owns critical section scenarios!g_locks+50
   - thread 306 waits for scenarios!g_locks, owned by thread 304
   - thread 306 is part of the deadlock above
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios!Stage  (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:274)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 40 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:62) (186, 189, 192, 195, 198, 201, 204, 207, 210, 213, 216, 219, 222, 225, 228, 231, 234, 237, 240, 243, 246, 249, 252, 255, 258, 261, 264, 267, 270, 273, 276, 279, 282, 285, 288, 291, 294, 297, 300, 303)
- 40 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:45) (184, 187, 190, 193, 196, 199, 202, 205, 208, 211, 214, 217, 220, 223, 226, 229, 232, 235, 238, 241, 244, 247, 250, 253, 256, 259, 262, 265, 268, 271, 274, 277, 280, 283, 286, 289, 292, 295, 298, 301)
- 40 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:55) (185, 188, 191, 194, 197, 200, 203, 206, 209, 212, 215, 218, 221, 224, 227, 230, 233, 236, 239, 242, 245, 248, 251, 254, 257, 260, 263, 266, 269, 272, 275, 278, 281, 284, 287, 290, 293, 296, 299, 302)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\eval\scenarios.cpp:343) (0)

### Idle, collapsed
- 183 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-183)

### Limits of this summary
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.

### Next commands
- `!cs -s 7ff61ee3f630` - scenarios!g_locks+50 and its owner, thread 306
- `!cs -s 7ff61ee3f608` - scenarios!g_locks+28 and its owner, thread 305
- `!cs -s 7ff61ee3f5e0` - scenarios!g_locks and its owner, thread 304
- `~304s; kP` - waiting to enter a critical section (thread 304), with parameter values
- `~305s; kP` - waiting to enter a critical section (thread 305), with parameter values
- `~306s; kP` - waiting to enter a critical section (thread 306), with parameter values
