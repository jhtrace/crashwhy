## Core triage: decompress_frame_fuzzer, SIGABRT, 1 thread
glibc said: "*** Error in `/out/decompress_frame_fuzzer': double free or corruption (!prev): 0x08fadea0 ***"

### Most likely cause
- **Heap corruption detected by glibc** ("*** Error in `/out/decompress_frame_fuzzer': double free or corruption (!prev): 0x08fadea0 ***"). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): librt.so.1
Other vendors' modules (no debug info): decompress_frame_fuzzer

### Stack of thread 1 (LWP 1831), which got the signal
    #0  ?? (0xe900c1ec, no module)
    #1  libc.so.6!raise
    #2  libc.so.6!abort
    #3  libc.so.6+0x4f06c
    #4  libc.so.6+0x55047
    #5  libc.so.6+0x55871
    #6  decompress_frame_fuzzer!my_free
    #7  decompress_frame_fuzzer!destroy_thread_context
    #8  decompress_frame_fuzzer!free_thread_context
    #9  decompress_frame_fuzzer!blosc2_getitem
    #10 decompress_frame_fuzzer!get_coffset
    #11 decompress_frame_fuzzer!frame_get_lazychunk
    ... 7 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
