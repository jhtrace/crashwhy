## Thread triage: 4 threads, 2 groups, 3 idle
Your modules (frames marked `>`): croaring_fuzzer_cc
- croaring_fuzzer_cc: built Fri Dec  4 04:37:51 2026 (6B12439F), D:\wout\bin\42522072\croaring_fuzzer_cc.exe

### Event: Fail fast (__fastfail) (c0000409) on thread 0 (tid 1cc0)
- Fail fast code 0x7 FAST_FAIL_FATAL_APP_EXIT: abort() or std::terminate (FATAL_APP_EXIT), not a buffer overrun.
Stack at the exception (`.ecxr`), with the variables of your frames:
    ucrtbase!abort
    ucrtbase!common_assert_to_stderr_direct
    ucrtbase!common_assert_to_stderr<wchar_t>
    ucrtbase!wassert
  > croaring_fuzzer_cc!LLVMFuzzerTestOneInput  (D:\asrc\42522072\port\croaring_fuzzer_cc.cc:138)
        class std::vector<unsigned int,std::allocator<unsigned int> > b_as_array = { size=0x5 }
        class roaring::Roaring d = class roaring::Roaring
        class std::vector<unsigned int,std::allocator<unsigned int> > bitmap_data_a = { size=0x1f4 }
        class std::vector<unsigned int,std::allocator<unsigned int> > bitmap_data_b = { size=0x1f4 }
        class std::vector<char,std::allocator<char> > read_buffer = ";0"
        class roaring::Roaring c = class roaring::Roaring
        bool is_equal = false
        class roaring::Roaring f = class roaring::Roaring
        class roaring::Roaring moved = class roaring::Roaring
        class roaring::RoaringSetBitForwardIterator b_iter = class roaring::RoaringSetBitForwardIterator
        class std::vector<char,std::allocator<char> > write_buffer = ""
        class roaring::Roaring b = class roaring::Roaring
        ... 6 more variables
  > croaring_fuzzer_cc!main  (D:\wout\bin\42522072\driver.c:21)
        int argc = 0n221663504
        long n = 0n2076
        struct _iobuf * f = 0x000001b2`0d3606b0
        unsigned char * buf = 0x000001b2`0d369f80 ";0"
  > croaring_fuzzer_cc!invoke_main  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:78)
  > croaring_fuzzer_cc!__scrt_common_main_seh  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:288)
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Idle, collapsed
- 3 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-3)

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
