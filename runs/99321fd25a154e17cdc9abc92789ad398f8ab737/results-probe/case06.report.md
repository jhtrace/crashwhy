## Thread triage: 46 threads, 7 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 04:21:16 2026 (6B0F9CBC), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 04:21:19 2026 (6B0F9CBF), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- A heap overrun: scenarios+0x9130 passes `scenarios+0x1bc18` (a 48-byte block), the heap block just before the damaged one, to scenarios+0x115e5; it is called from scenarios+0x9a20, where thread 44 is now. That copy writing past the end of the block is the likely corruption; the thread that crashed only found it later. Check the length it copies against the size the block was allocated with.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Event: Heap corruption (c0000374) on thread 45 (tid 1788)
- The heap found its own data damaged during a call from scenarios+0x9197: a double free, a write past a block, or a write to freed memory. The damage may have been done earlier by other code; page heap (`gflags /p /enable <app>.exe /full`) stops the program at the bad write itself.
- The heap names the damaged block: 000002e4a0020890 (HEAP_FAILURE_BUFFER_OVERRUN).
- The block before it starts at 000002e4a0020850; a write past its end is the usual cause. Text found across the damaged header: "HELLO-FROM-PACKET-WRITER-THIS-PAYLOAD-IS-TOO-LONG-0 ... 23456789ABCDEF".
Stack at the exception (`.ecxr`), with the variables of your frames:
    ntdll!RtlReportFatalFailure
    ntdll!RtlReportCriticalFailure
    ntdll!RtlpHeapHandleError
    ntdll!RtlpHpHeapHandleError
    ntdll!RtlpLogHeapFailure
    ntdll!RtlpAnalyzeHeapFailure
    ntdll!RtlpFreeHeap
    ntdll!RtlFreeHeap
  > scenarios+0x9197
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Who else touches it, from the code
- `scenarios+0x1bc18`: holds a pointer into the block before the damaged one.
  - scenarios+0x9130: call scenarios+0x115e5
  - scenarios+0xded0: write (thread 0 inside now)
  - scenarios+0x9130 passes it to scenarios+0x115e5; it is called from scenarios+0x9a20 (thread 44 is in it now): the likely write past the end of that block.

### Threads worth a look, most suspicious first
1. 1 thread (44): waiting on a handle or event
   - runs code that uses scenarios+0x1bc18, the heap block just before the damaged one: the likely writer past its end (see below)
      ntdll!NtWaitForSingleObject
      KERNELBASE!WaitForSingleObjectEx
    > scenarios+0x9a30
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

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
- `.ecxr; kP` - the faulting thread 45's stack with parameter values
- `!cs -s 2e4a00202c0` - +a00202c0 and its owner, thread 45
- `~44s; kP` - waiting on a handle or event (thread 44), with parameter values
