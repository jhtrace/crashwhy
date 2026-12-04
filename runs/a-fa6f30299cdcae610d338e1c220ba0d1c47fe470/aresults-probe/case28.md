## Core triage: decoder_fuzzer, SIGABRT, 1 thread
glibc said: "*** Error in `/out/decoder_fuzzer': double free or corruption (!prev): 0x098dc8b8 ***"

### Most likely cause
- **Heap corruption detected by glibc** ("*** Error in `/out/decoder_fuzzer': double free or corruption (!prev): 0x098dc8b8 ***"). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): none found
Other vendors' modules (no debug info): decoder_fuzzer

### Stack of thread 1 (LWP 224), which got the signal
    #0  ?? (0xec5d31ec, no module)
    #1  libc.so.6!raise
    #2  libc.so.6!abort
    #3  libc.so.6+0x4fc3c
    #4  libc.so.6+0x55bb7
    #5  libc.so.6+0x564f1
    #6  decoder_fuzzer!WelsCommon::WelsFree
    #7  decoder_fuzzer!WelsCommon::CMemoryAlign::WelsFree
    #8  decoder_fuzzer!WelsDec::FreePicture
    #9  decoder_fuzzer!WelsDec::DestroyPicBuff
    #10 decoder_fuzzer!WelsDec::WelsRequestMem
    #11 decoder_fuzzer!WelsDec::SyncPictureResolutionExt
    ... 12 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
