## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 05:10:54 2026 (6B0FA85E), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 05:10:57 2026 (6B0FA861), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- A value your code writes as data was followed as a pointer: thread 44 crashed on 0x454e4f44 ("DONE" as text), which it took from `scenarios+0x1ccd8`. scenarios+0x96e0 stores exactly that value, right after calling scenarios+0xa0a0, which writes `scenarios+0x1ccd8`. That is a write to an object after it was handed back: while an object is free, the pool keeps its free-list link in it, and the next allocation followed the value you wrote. Fix scenarios+0x96e0: finish with the object before releasing it.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Event: Access violation (c0000005) on thread 44 (tid 8ec)
- It tried to read address 00000000454e4f44.
- Nothing readable was there when it crashed: memory already freed (use after free), a pointer never set, or a corrupted one.
Stack at the exception (`.ecxr`), with the variables of your frames:
  > scenarios+0x90f1
  > scenarios+0x9c9b
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Who else touches it, from the code
- `scenarios+0x1ccd8`: the pointer the faulting instruction read through; thread 44 is on it.
  - scenarios+0x90d0: read, write (thread 44 inside now)
  - scenarios+0xa0a0: read, write
  - scenarios+0x90d0 also stores to it.
  - scenarios+0xa0a0 also stores to it.

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios+0xaf46 (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios+0x9d7f (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios+0x9440 (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios+0xf386 (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.

### Next commands
- `.ecxr; kP` - the faulting thread 44's stack with parameter values
