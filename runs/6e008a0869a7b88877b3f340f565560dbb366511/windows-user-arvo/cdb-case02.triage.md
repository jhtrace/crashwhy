## Thread triage: 4 threads, 2 groups, 3 idle
Your modules (frames marked `>`): cmsIT8_load_fuzzer
- cmsIT8_load_fuzzer: built Fri Dec  4 04:37:25 2026 (6B124385), D:\wout\bin\42534463\cmsIT8_load_fuzzer.exe

### Event: Heap corruption (c0000374) on thread 0 (tid 23fc)
- The heap found its own data damaged during a call from ucrtbase!free_base: a double free, a write past a block, or a write to freed memory. The damage may have been done earlier by other code; page heap (`gflags /p /enable <app>.exe /full`) stops the program at the bad write itself.
- The heap names the damaged block: 00000197f7e9d5a0 (HEAP_FAILURE_FREELISTS_CORRUPTION).
Stack at the exception (`.ecxr`), with the variables of your frames:
    ntdll!RtlReportFatalFailure
    ntdll!RtlReportCriticalFailure
    ntdll!RtlpHeapHandleError
    ntdll!RtlpHpHeapHandleError
    ntdll!RtlpLogHeapFailure
    ntdll!RtlpFreeHeap
    ntdll!RtlFreeHeap
    ucrtbase!free_base
  > cmsIT8_load_fuzzer!_cmsFree  (D:\wout\work\lcms-42534463\src\cmserr.c:299)
        struct _cmsContext_struct * ContextID = 0x00000000`00000000
        void * Ptr = 0x00000197`f7e93590
  > cmsIT8_load_fuzzer!cmsIT8Free  (D:\wout\work\lcms-42534463\src\cmscgats.c:1164)
        void * hIT8 = 0x00000000`00000000
        struct struct_it8 * it8 = 0x00000197`f7e4ff60
        struct _OwnedMem * n = 0x00000197`f7e41f70
        struct _OwnedMem * p = 0x00000197`f7e41e30
  > cmsIT8_load_fuzzer!cmsIT8LoadFromMem  (D:\wout\work\lcms-42534463\src\cmscgats.c:2545)
        struct _cmsContext_struct * ContextID = 0x00000000`00000000
        void * Ptr = 0x00000197`f7e46110
        unsigned int len = 0x1094
        void * hIT8 = 0x00000197`f7e4ff60
        int type = 0n1
  > cmsIT8_load_fuzzer!LLVMFuzzerTestOneInput  (D:\asrc\42534463\port\cmsIT8_load_fuzzer.c:27)
  > cmsIT8_load_fuzzer!main  (D:\wout\bin\42534463\driver.c:21)
  > cmsIT8_load_fuzzer!invoke_main  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:78)
    ... 3 more frames

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Idle, collapsed
- 3 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-3)

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
- `!cs -s 197f7e202c0` - +f7e202c0 and its owner, thread 0
