## Thread triage: 4 threads, 2 groups, 3 idle
Your modules (frames marked `>`): pcre2_fuzzer
- pcre2_fuzzer: built Fri Dec  4 04:38:11 2026 (6B1243B3), D:\wout\bin\42539342\pcre2_fuzzer.exe

### Event: Fail fast (__fastfail) (c0000409) on thread 0 (tid 874)
- Fail fast code 0x2 FAST_FAIL_STACK_COOKIE_CHECK_FAILURE: a stack buffer overrun (/GS cookie check failed).
Stack at the exception (`.ecxr`), with the variables of your frames:
  > pcre2_fuzzer!__report_gsfailure  (F:\1\s\src\vctools\crt\vcstartup\src\gs\gs_report.c:39)
        unsigned int64 stack_cookie = 0x000000ef`add9cfb0
  > pcre2_fuzzer!__GSHandlerCheck  (F:\1\s\src\vctools\crt\vcstartup\src\gs\amd64\gshandler.cpp:143)
        struct _EXCEPTION_RECORD * ExceptionRecord = 0x000000ef`add9cac0
        struct _CONTEXT * ContextRecord = 0x00007ff6`1b2d74a4
    ntdll!RtlpExecuteHandlerForException
    ntdll!RtlDispatchException
    ntdll!KiUserExceptionDispatch
    VCRUNTIME140!memset
  > pcre2_fuzzer!pcre2_match_8  (D:\wout\work\pcre2-42539342\src\pcre2_match.c:6228)
        unsigned char * subject = 0x00000288`ddda8340 "(^)++|(^)++|(^)++|(^)++|(^)+???"
        unsigned int64 length = 0x3e8
        unsigned int64 start_offset = 0
        unsigned int options = 0x200d
        struct pcre2_real_match_data_8 * match_data = 0x00000288`ddddb830
        struct pcre2_real_match_context_8 * mcontext = 0xffffffff`ffffffff
        struct match_block_8 actual_match_block = struct match_block_8
        unsigned char *[1280] stack_frames_vector = unsigned char *[1280]
        unsigned char * start_match = 0x00000288`ddda8340 "(^)++|(^)++|(^)++|(^)++|(^)+???"
        unsigned int64 frame_size = 0x3cd8
        int utf = 0n0
        struct pcre2_real_code_8 * re = 0x00000288`ddda9df0
        ... 1 more variables
    0xffffffff`ffffffff  x 65

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Idle, collapsed
- 3 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-3)

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
