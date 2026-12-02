## Thread triage: 420 threads, 11 groups, 243 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 00:22:54 2026 (6B0F64DE), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Threads worth a look, most suspicious first
1. 1 thread (404): running in your code, 5437 ms user CPU
   - running in your code while other threads wait for a critical section whose owner this dump cannot show: a candidate owner
    > scenarios!CompressBackups  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:366)
          void * __formal = 0x00000000`00000000
          unsigned int64 x = 0x9482a6a4`092430d9
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
2. 1 thread (407): waiting to enter a critical section
   - thread 407 waits for critical section scenarios!g_ioLock (read from its stack; this dump does not record the owner)
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios!WriteJournal  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:339)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
3. 12 threads (408-419): waiting for an SRW lock (owner not recorded)
   - SRW locks do not record their owner. The holder is usually a thread that took the same lock in your code and is now blocked elsewhere; check the groups above that wait with your code on the stack.
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpAcquireSRWLockSharedContended
      ntdll!RtlAcquireSRWLockShared
    > scenarios!ReadCache  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:358)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
4. 1 thread (406): waiting for an SRW lock (owner not recorded)
   - SRW locks do not record their owner. The holder is usually a thread that took the same lock in your code and is now blocked elsewhere; check the groups above that wait with your code on the stack.
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpAcquireSRWLockSharedContended
      ntdll!RtlAcquireSRWLockShared
    > scenarios!CompactSegments  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:349)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
5. 1 thread (405): waiting on a handle or event
   - blocked with your code on the stack while other threads wait for an SRW lock: a candidate holder, if this code takes that lock
      ntdll!NtWaitForSingleObject
      KERNELBASE!WaitForSingleObjectEx
    > scenarios!FlushCacheToDisk  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:331)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 40 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:78) (246, 250, 254, 258, 262, 266, 270, 274, 278, 282, 286, 290, 294, 298, 302, 306, 310, 314, 318, 322, 326, 330, 334, 338, 342, 346, 350, 354, 358, 362, 366, 370, 374, 378, 382, 386, 390, 394, 398, 402)
- 40 x waiting on a handle or event in scenarios!HandleFrame (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:93) (247, 251, 255, 259, 263, 267, 271, 275, 279, 283, 287, 291, 295, 299, 303, 307, 311, 315, 319, 323, 327, 331, 335, 339, 343, 347, 351, 355, 359, 363, 367, 371, 375, 379, 383, 387, 391, 395, 399, 403)
- 40 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:61) (244, 248, 252, 256, 260, 264, 268, 272, 276, 280, 284, 288, 292, 296, 300, 304, 308, 312, 316, 320, 324, 328, 332, 336, 340, 344, 348, 352, 356, 360, 364, 368, 372, 376, 380, 384, 388, 392, 396, 400)
- 40 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:71) (245, 249, 253, 257, 261, 265, 269, 273, 277, 281, 285, 289, 293, 297, 301, 305, 309, 313, 317, 321, 325, 329, 333, 337, 341, 345, 349, 353, 357, 361, 365, 369, 373, 377, 381, 385, 389, 393, 397, 401)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:582) (0)

### Idle, collapsed
- 243 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-243)

### Limits of this summary
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `~404s; kP` - running in your code (thread 404), with parameter values
- `~407s; kP` - waiting to enter a critical section (thread 407), with parameter values
- `~408s; kP` - waiting for an SRW lock (owner not recorded) (thread 408), with parameter values
- `~406s; kP` - waiting for an SRW lock (owner not recorded) (thread 406), with parameter values
- `~405s; kP` - waiting on a handle or event (thread 405), with parameter values
