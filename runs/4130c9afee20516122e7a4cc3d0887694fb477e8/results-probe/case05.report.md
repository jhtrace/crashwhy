## Thread triage: 45 threads, 6 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 04:17:56 2026 (6B0F9BF4), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 04:17:59 2026 (6B0F9BF7), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Event: Access violation (c0000005) on thread 44 (tid 1d9c)
- It tried to read address 00000179c24e0000.
- Nothing readable was there when it crashed: memory already freed (use after free), a pointer never set, or a corrupted one.
Stack at the exception (`.ecxr`), with the variables of your frames:
  > codec!Codec_Checksum
  > scenarios+0xa9a6
  > scenarios+0xa9d9
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Who else touches it, from the code
- `scenarios+0x1bc48`: the pointer scenarios passed to codec!Codec_Checksum, where the crash is; thread 44 is on it.
  - scenarios+0x9eb0: call
  - scenarios+0xa990: call (thread 44 inside now)
  - scenarios+0xded0: write (thread 0 inside now)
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
