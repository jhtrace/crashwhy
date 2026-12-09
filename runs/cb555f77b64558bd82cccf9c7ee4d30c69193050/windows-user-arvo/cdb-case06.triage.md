## Thread triage: 4 threads, 2 groups, 3 idle
Your modules (frames marked `>`): libpng_read_fuzzer
- libpng_read_fuzzer: built Fri Dec  4 04:38:25 2026 (6B1243C1), D:\wout\bin\42498959\libpng_read_fuzzer.exe

### Event: Access violation (c0000005) on thread 0 (tid bb0)
- It tried to write address 000001e231a48000.
- Nothing readable was there when it crashed: memory already freed (use after free), a pointer never set, or a corrupted one.
Stack at the exception (`.ecxr`), with the variables of your frames:
    VCRUNTIME140!memcpy_avx_no_faststring_amd
  > libpng_read_fuzzer!png_combine_row  (D:\wout\work\libpng-42498959\pngrutil.c:3658)
        struct png_struct_def * png_ptr = 0x000001e2`31a3faf0
        unsigned char * dp = 0x00000000`00000080 "--- memory read error at address 0x00000000`00000080 ---"
        int display = 0n-1
        unsigned char * sp = 0x00007ffa`a060b075 "???"
        unsigned int end_mask = 0
        unsigned int64 row_width = 0x80
        unsigned char end_byte = 0x00 ''
        unsigned char * end_ptr = 0x00000000`00000000 ""
        unsigned int pixel_depth = 0x20
        unsigned int mask = 0xa05f0000
        unsigned int m = 0x31a49ee0
        unsigned int [2][3][6] row_mask = unsigned int [2][3][6]
        ... 1 more variables
  > libpng_read_fuzzer!png_read_row  (D:\wout\work\libpng-42498959\pngread.c:608)
        struct png_struct_def * png_ptr = 0x000001e2`31a3faf0
        unsigned char * row = 0x000001e2`31a47fc0 "???"
        unsigned char * dsp_row = 0x00000000`00000000 ""
        struct png_row_info_struct row_info = struct png_row_info_struct
  > libpng_read_fuzzer!LLVMFuzzerTestOneInput  (D:\wout\work\libpng-42498959\contrib\oss-fuzz\libpng_read_fuzzer.cc:177)
        unsigned char * data = 0x000001e2`31a38fd0 "???"
        unsigned int64 size = 0x2f
        int compression_type = 0n0
        int filter_type = 0n0
        int bit_depth = 0n16
        int passes = 0n1
        class std::vector<unsigned char,std::allocator<unsigned char> > v = { size=0x2f }
        unsigned int width = 0x20
        int interlace_type = 0n0
        struct PngObjectHandler png_handler = struct PngObjectHandler
        int color_type = 0n0
        unsigned int height = 0x2020
        ... 2 more variables
  > libpng_read_fuzzer!main  (D:\wout\bin\42498959\driver.c:21)
  > libpng_read_fuzzer!invoke_main  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:78)
  > libpng_read_fuzzer!__scrt_common_main_seh  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:288)
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Idle, collapsed
- 3 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-3)

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
