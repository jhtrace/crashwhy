## Thread triage: 420 threads, 11 groups, 243 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 05:04:30 2026 (6B0FA6DE), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 05:04:34 2026 (6B0FA6E2), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- A deadlock through locks and events: thread 405 in scenarios+0x982e waits for handle `scenarios+0x1cc48`, which thread 407 can set; thread 407 in scenarios+0xaf7c waits for critical section `scenarios+0x1cc20`, which thread 406 can release; thread 406 in scenarios+0x93d9 waits for SRW lock `scenarios+0x1cc18`, which thread 405 can release. Each waits for the next, so none can move. Check the order these functions take the locks and set the events in (read from the code: a dump does not record SRW lock holders or who would set an event).
- Busy CPU in your code: thread 404 is looping in scenarios+0x9470 (4.0 s of CPU), with no call inside the loop. Check what should end it.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Deadlock through locks and events, read from the code
- thread 405 waits for handle scenarios+0x1cc48, which thread 407 can release; thread 407 waits for critical section scenarios+0x1cc20, which thread 406 can release; thread 406 waits for SRW lock scenarios+0x1cc18, which thread 405 can release (405 -> 407 -> 406 -> 405).
- SRW lock holders and event setters are not recorded in a dump; they are read from which functions take the lock or set the event and which threads are inside those functions now.

### Who else touches it, from the code
- `scenarios+0x1cc18`: the SRW lock these threads wait for; threads 406, 408-419 are on it.
  - scenarios+0x93b0: acquire, call (thread 406 inside now)
  - scenarios+0x9800: call (thread 405 inside now)
  - scenarios+0x9f10: acquire, call (threads 408-419 inside now)
  - Thread 405 is inside a function that passes it to a call this dump cannot name (no symbols): a possible holder.
- `scenarios+0x1cc20`: the critical section these threads wait for; thread 407 is on it.
  - scenarios+0x93b0: enter, call (thread 406 inside now)
  - scenarios+0xaf60: enter, call (thread 407 inside now)
  - scenarios+0xe410: call (thread 0 inside now)
  - Thread 406 is inside a function that takes it and not waiting for it: the likely holder.
- `scenarios+0x1cc48`: the handle these threads wait on (kept in this variable); thread 405 is on it.
  - scenarios+0x9800: wait (thread 405 inside now)
  - scenarios+0xaf60: call (thread 407 inside now)
  - scenarios+0xe410: write (thread 0 inside now)
  - scenarios+0xaf60 passes it to a call; thread 407 is inside it and would do so if it got that far.

### Threads worth a look, most suspicious first
1. 1 thread (405): waiting on a handle or event
   - could release SRW lock scenarios+0x1cc18 that threads 406, 408-419 wait for: it is inside code that takes or signals it (read from the code, see below)
   - part of the wait cycle below
   - blocked with your code on the stack while other threads wait for an SRW lock: a candidate holder, if this code takes that lock
      ntdll!NtWaitForSingleObject
      KERNELBASE!WaitForSingleObjectEx
    > scenarios+0x982e
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
2. 1 thread (406): waiting for an SRW lock (owner not recorded)
   - could release critical section scenarios+0x1cc20 that thread 407 waits for: it is inside code that takes or signals it (read from the code, see below)
   - part of the wait cycle below
   - SRW locks do not record their owner. The holder is usually a thread that took the same lock in your code and is now blocked elsewhere; check the groups above that wait with your code on the stack.
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpAcquireSRWLockSharedContended
      ntdll!RtlAcquireSRWLockShared
    > scenarios+0x93d9
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
3. 1 thread (407): waiting to enter a critical section
   - could set handle scenarios+0x1cc48 that thread 405 waits for: it is inside code that takes or signals it (read from the code, see below)
   - part of the wait cycle below
   - thread 407 waits for critical section 7ff737fbcc20 (read from its stack; this dump does not record the owner)
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpWaitOnCriticalSection
      ntdll!RtlpEnterCriticalSectionContended
      ntdll!RtlEnterCriticalSection
    > scenarios+0xaf7c
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
4. 1 thread (404): running in your code, 4031 ms user CPU
   - running in your code while other threads wait for a critical section whose owner this dump cannot show: a candidate owner
    > scenarios+0x9475
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart
5. 12 threads (408-419): waiting for an SRW lock (owner not recorded)
   - SRW locks do not record their owner. The holder is usually a thread that took the same lock in your code and is now blocked elsewhere; check the groups above that wait with your code on the stack.
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlpAcquireSRWLockSharedContended
      ntdll!RtlAcquireSRWLockShared
    > scenarios+0x9f2c
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 40 x waiting on a handle or event in scenarios+0xaf46 (246, 250, 254, 258, 262, 266, 270, 274, 278, 282, 286, 290, 294, 298, 302, 306, 310, 314, 318, 322, 326, 330, 334, 338, 342, 346, 350, 354, 358, 362, 366, 370, 374, 378, 382, 386, 390, 394, 398, 402)
- 40 x waiting on a handle or event in scenarios+0x9919 (247, 251, 255, 259, 263, 267, 271, 275, 279, 283, 287, 291, 295, 299, 303, 307, 311, 315, 319, 323, 327, 331, 335, 339, 343, 347, 351, 355, 359, 363, 367, 371, 375, 379, 383, 387, 391, 395, 399, 403)
- 40 x sleeping in scenarios+0x9d7f (244, 248, 252, 256, 260, 264, 268, 272, 276, 280, 284, 288, 292, 296, 300, 304, 308, 312, 316, 320, 324, 328, 332, 336, 340, 344, 348, 352, 356, 360, 364, 368, 372, 376, 380, 384, 388, 392, 396, 400)
- 40 x waiting for I/O completion in scenarios+0x9440 (245, 249, 253, 257, 261, 265, 269, 273, 277, 281, 285, 289, 293, 297, 301, 305, 309, 313, 317, 321, 325, 329, 333, 337, 341, 345, 349, 353, 357, 361, 365, 369, 373, 377, 381, 385, 389, 393, 397, 401)
- 1 x sleeping in scenarios+0xf386 (0)

### Idle, collapsed
- 243 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-243)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `~405s; kP` - waiting on a handle or event (thread 405), with parameter values
- `~406s; kP` - waiting for an SRW lock (owner not recorded) (thread 406), with parameter values
- `~407s; kP` - waiting to enter a critical section (thread 407), with parameter values
- `~404s; kP` - running in your code (thread 404), with parameter values
- `~408s; kP` - waiting for an SRW lock (owner not recorded) (thread 408), with parameter values
