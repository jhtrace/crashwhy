## Thread triage: 4 threads, 2 groups, 3 idle
Your modules (frames marked `>`): round_trip_fuzzer
- round_trip_fuzzer: built Fri Dec  4 04:37:11 2026 (6B124377), D:\wout\bin\42513177\round_trip_fuzzer.exe

### Event: Heap corruption (c0000374) on thread 0 (tid b14)
- The heap found its own data damaged during a call from ucrtbase!free_base: a double free, a write past a block, or a write to freed memory. The damage may have been done earlier by other code; page heap (`gflags /p /enable <app>.exe /full`) stops the program at the bad write itself.
- The heap names the damaged block: 0000029347bcff5f (HEAP_FAILURE_INVALID_ARGUMENT).
Stack at the exception (`.ecxr`), with the variables of your frames:
    ntdll!RtlReportFatalFailure
    ntdll!RtlReportCriticalFailure
    ntdll!RtlpHeapHandleError
    ntdll!RtlpHpHeapHandleError
    ntdll!RtlpLogHeapFailure
    ntdll!RtlFreeHeap
    ucrtbase!free_base
  > round_trip_fuzzer!LLVMFuzzerTestOneInput  (D:\wout\work\lz4-42513177\ossfuzz\round_trip_fuzzer.c:112)
        unsigned char * data = 0x00000293`47ba9270 "`???"
        char * rt = 0x00000293`47ba9290 " ???"
        unsigned int64 partialCapacity = 0
        struct FUZZ_dataProducer_s * producer = 0x00000293`47bb1ff0
        int dstSize = 0n1
        char * dst = 0x00000293`47bcff5f ""
        char * partial = 0x00000293`47ba8420 "???"
  > round_trip_fuzzer!main  (D:\wout\bin\42513177\driver.c:21)
        int argc = 0n1203448736
        long n = 0n0
        struct _iobuf * f = 0x00000293`47bbe520
        unsigned char * buf = 0x00000293`47ba9270 "`???"
  > round_trip_fuzzer!invoke_main  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:78)
  > round_trip_fuzzer!__scrt_common_main_seh  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:288)
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Idle, collapsed
- 3 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-3)

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
