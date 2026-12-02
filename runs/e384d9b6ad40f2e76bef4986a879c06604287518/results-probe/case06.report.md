## Thread triage: 420 threads, 11 groups, 243 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 05:04:30 2026 (6B0FA6DE), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 05:04:34 2026 (6B0FA6E2), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- A deadlock through locks and events: thread 405 in scenarios!FlushCacheToDisk (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:360) waits for handle `scenarios!g_journalDone`, which thread 407 can set; thread 407 in scenarios!WriteJournal (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:368) waits for critical section `scenarios!g_ioLock`, which thread 406 can release; thread 406 in scenarios!CompactSegments (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:378) waits for SRW lock `scenarios!g_cacheLock`, which thread 405 can release. Each waits for the next, so none can move. Check the order these functions take the locks and set the events in (read from the code: a dump does not record SRW lock holders or who would set an event).
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Deadlock through locks and events, read from the code
- thread 405 waits for handle scenarios!g_journalDone, which thread 407 can release; thread 407 waits for critical section scenarios!g_ioLock, which thread 406 can release; thread 406 waits for SRW lock scenarios!g_cacheLock, which thread 405 can release (405 -> 407 -> 406 -> 405).
- SRW lock holders and event setters are not recorded in a dump; they are read from which functions take the lock or set the event and which threads are inside those functions now.

### Who else touches it, from the code
- `scenarios!g_cacheLock`: the SRW lock these threads wait for; threads 406, 408-419 are on it.
  - scenarios!CompactSegments: acquire, release (thread 406 inside now)
  - scenarios!FlushCacheToDisk: acquire, release (thread 405 inside now)
  - scenarios!ReadCache: acquire, release (threads 408-419 inside now)
  - Thread 405 is inside a function that takes it and not waiting for it: the likely holder.
- `scenarios!g_ioLock`: the critical section these threads wait for; thread 407 is on it.
  - scenarios!CompactSegments: enter, leave (thread 406 inside now)
  - scenarios!WriteJournal: enter, leave (thread 407 inside now)
  - scenarios!main: init (thread 0 inside now)
  - Thread 406 is inside a function that takes it and not waiting for it: the likely holder.
- `scenarios!g_journalDone`: the handle these threads wait on (kept in this variable); thread 405 is on it.
  - scenarios!FlushCacheToDisk: wait (thread 405 inside now)
  - scenarios!WriteJournal: signal (thread 407 inside now)
  - scenarios!main: write (thread 0 inside now)
  - scenarios!WriteJournal signals it; thread 407 is inside it and would do so if it got that far.

### Threads worth a look, most suspicious first
1. 1 thread (405): waiting on a handle or event
   - could release SRW lock scenarios!g_cacheLock that threads 406, 408-419 wait for: it is inside code that takes or signals it (read from the code, see below)
   - part of the wait cycle below
   - blocked with your code on the stack while other threads wait for an SRW lock: a candidate holder, if this code takes that lock
      ntdll!NtWaitForSingleObject
      KERNELBASE!WaitForSingleObjectEx
    > scenarios!FlushCacheToDisk  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:360)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
2. 1 thread (406): waiting for an SRW lock (owner not recorded)
   - could release critical section scenarios!g_ioLock that thread 407 waits for: it is inside code that takes or signals it (read from the code, see below)
   - part of the wait cycle below
   - SRW locks do not record their owner. The holder is usually a thread that took the same lock in your code and is now blocked elsewhere; check the groups above that wait with your code on the stack.
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpAcquireSRWLockSharedContended
      ntdll!RtlAcquireSRWLockShared
    > scenarios!CompactSegments  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:378)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
3. 1 thread (407): waiting to enter a critical section
   - could set handle scenarios!g_journalDone that thread 405 waits for: it is inside code that takes or signals it (read from the code, see below)
   - part of the wait cycle below
   - thread 407 waits for critical section scenarios!g_ioLock (read from its stack; this dump does not record the owner)
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios!WriteJournal  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:368)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
4. 1 thread (404): running in your code, 4031 ms user CPU
   - running in your code while other threads wait for a critical section whose owner this dump cannot show: a candidate owner
    > scenarios!CompressBackups  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:395)
          void * __formal = 0x00000000`00000000
          unsigned int64 x = 0xd58b7880`8b47ac64
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
5. 12 threads (408-419): waiting for an SRW lock (owner not recorded)
   - SRW locks do not record their owner. The holder is usually a thread that took the same lock in your code and is now blocked elsewhere; check the groups above that wait with your code on the stack.
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpAcquireSRWLockSharedContended
      ntdll!RtlAcquireSRWLockShared
    > scenarios!ReadCache  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:387)
          void * __formal = 0x00000000`00000000
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 40 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:107) (246, 250, 254, 258, 262, 266, 270, 274, 278, 282, 286, 290, 294, 298, 302, 306, 310, 314, 318, 322, 326, 330, 334, 338, 342, 346, 350, 354, 358, 362, 366, 370, 374, 378, 382, 386, 390, 394, 398, 402)
- 40 x waiting on a handle or event in scenarios!HandleFrame (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:122) (247, 251, 255, 259, 263, 267, 271, 275, 279, 283, 287, 291, 295, 299, 303, 307, 311, 315, 319, 323, 327, 331, 335, 339, 343, 347, 351, 355, 359, 363, 367, 371, 375, 379, 383, 387, 391, 395, 399, 403)
- 40 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:90) (244, 248, 252, 256, 260, 264, 268, 272, 276, 280, 284, 288, 292, 296, 300, 304, 308, 312, 316, 320, 324, 328, 332, 336, 340, 344, 348, 352, 356, 360, 364, 368, 372, 376, 380, 384, 388, 392, 396, 400)
- 40 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:100) (245, 249, 253, 257, 261, 265, 269, 273, 277, 281, 285, 289, 293, 297, 301, 305, 309, 313, 317, 321, 325, 329, 333, 337, 341, 345, 349, 353, 357, 361, 365, 369, 373, 377, 381, 385, 389, 393, 397, 401)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:942) (0)

### Idle, collapsed
- 243 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-243)

### Limits of this summary
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `~405s; kP` - waiting on a handle or event (thread 405), with parameter values
- `~406s; kP` - waiting for an SRW lock (owner not recorded) (thread 406), with parameter values
- `~407s; kP` - waiting to enter a critical section (thread 407), with parameter values
- `~404s; kP` - running in your code (thread 404), with parameter values
- `~408s; kP` - waiting for an SRW lock (owner not recorded) (thread 408), with parameter values
