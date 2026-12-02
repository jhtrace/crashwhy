## Thread triage: 46 threads, 7 groups, 27 idle
Your modules (frames marked `>`): codec, scenarios
- codec: built Wed Dec  2 04:21:16 2026 (6B0F9CBC), D:\a\mcp-windbg\mcp-windbg\out\x64\codec.dll
- scenarios: built Wed Dec  2 04:21:19 2026 (6B0F9CBF), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- A heap overrun: scenarios!BuildPacket passes `scenarios!g_packet` (a 48-byte block), the heap block just before the damaged one, to strcpy (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:485); it is called from scenarios!PacketWriter (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:491), where thread 44 is now. That copy writing past the end of the block is the likely corruption; the thread that crashed only found it later. Check the length it copies against the size the block was allocated with.
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Event: Heap corruption (c0000374) on thread 45 (tid 1788)
- The heap found its own data damaged during a call from scenarios!CacheJanitor: a double free, a write past a block, or a write to freed memory. The damage may have been done earlier by other code; page heap (`gflags /p /enable <app>.exe /full`) stops the program at the bad write itself.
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
  > scenarios!CacheJanitor  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:498)
        void * __formal = 0x00000000`00000000
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Who else touches it, from the code
- `scenarios!g_packet`: holds a pointer into the block before the damaged one.
  - scenarios!BuildPacket: call strcpy
  - scenarios!main: write (thread 0 inside now)
  - scenarios!BuildPacket passes it to strcpy; it is called from scenarios!PacketWriter (thread 44 is in it now): the likely write past the end of that block.

### Threads worth a look, most suspicious first
1. 1 thread (44): waiting on a handle or event
   - runs code that uses scenarios!g_packet, the heap block just before the damaged one: the likely writer past its end (see below)
      ntdll!NtWaitForSingleObject
      KERNELBASE!WaitForSingleObjectEx
    > scenarios!PacketWriter  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:492)
      kernel32!BaseThreadInitThunk
      ntdll!RtlUserThreadStart

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:93) (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:76) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:86) (29, 32, 35, 38, 41)
- 1 x sleeping in scenarios!main (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:738) (0)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Next commands
- `.ecxr; kP` - the faulting thread 45's stack with parameter values
- `!cs -s 2e4a00202c0` - +a00202c0 and its owner, thread 45
- `~44s; kP` - waiting on a handle or event (thread 44), with parameter values
