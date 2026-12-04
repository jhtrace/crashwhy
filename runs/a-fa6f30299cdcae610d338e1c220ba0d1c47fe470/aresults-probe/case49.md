## Core triage: coder_PTIF_fuzzer, SIGABRT, 1 thread
glibc said: "*** Error in `/out/coder_PTIF_fuzzer': double free or corruption (top): 0x0000000028d25960 ***"

### Most likely cause
- **Heap corruption detected by glibc** ("*** Error in `/out/coder_PTIF_fuzzer': double free or corruption (top): 0x0000000028d25960 ***") in `MagickPanicSignalHandler (magick.c:827)`. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): coder_PTIF_fuzzer

### Stack of thread 1 (LWP 44312), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
  > #2  MagickPanicSignalHandler (magick.c:827)
    #3  <signal handler called>
    #4  libc.so.6!raise
    #5  libc.so.6!abort
    #6  libc.so.6+0x57f3a
    #7  libc.so.6+0x60aca
    #8  libc.so.6!free
  > #9  Magick::BlobRef::~BlobRef (BlobRef.cpp:47)
  > #10 Magick::Blob::~Blob (Blob.cpp:55)
  > #11 LLVMFuzzerTestOneInput (coder_fuzzer.cc:33)
    ... 4 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
