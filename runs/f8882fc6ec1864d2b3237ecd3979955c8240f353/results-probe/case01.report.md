## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 04:39:10 2026 (6B0FA0EE), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 04:39:14 2026 (6B0FA0F2), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- Use after free: thread 44 crashed using memory reached through `scenarios+0x1bc48` in scenarios+0xa990. scenarios+0x9eb0 frees what it points to and leaves the pointer as it was; no thread is in it now. The crash happened later, in code that still trusted the pointer, so the bug is in the code that frees it: clear or replace the pointer when freeing, and make sure nothing still uses the object then.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Event: Access violation (c0000005) on thread 44 (tid 163c)
- It tried to read address 000001fe66230000.
- Nothing readable was there when it crashed: memory already freed (use after free), a pointer never set, or a corrupted one.
Stack at the exception (`.ecxr`), with the variables of your frames:
  > codec!Codec_Checksum
  > scenarios+0xa9a6
  > scenarios+0xa9d9
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Who else touches it, from the code
- `scenarios+0x1bc48`: the pointer scenarios+0xa9a6 passed to codec!Codec_Checksum, where the crash is; thread 44 is on it.
  - scenarios+0x9eb0: free
  - scenarios+0xa990: call (thread 44 inside now)
  - scenarios+0xded0: write (thread 0 inside now)
  - scenarios+0x9eb0 frees what it points to and does not clear the pointer.
  - scenarios+0xded0 also stores to it.

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios+0xaa06 (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios+0x9a8f (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios+0x92f0 (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios+0xec39 (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No symbols for scenarios: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.

### Next commands
- `.ecxr; kP` - the faulting thread 44's stack with parameter values
