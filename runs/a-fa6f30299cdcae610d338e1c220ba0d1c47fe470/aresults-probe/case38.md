## Core triage: fuzz_dissect_packet, SIGABRT, 1 thread
glibc said: "free(): invalid pointer"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): invalid pointer") in `Flow::~Flow (Flow.cpp:437)`, which frees the block at 0x12dc1bfc. Its header's size field is 0x0 (not a valid size). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): fuzz_dissect_packet

### Stack of thread 1 (LWP 24048), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x744fc
  > #5  Flow::~Flow (Flow.cpp:437)
  > #6  Flow::~Flow (Flow.cpp:327)
  > #7  GenericHash::cleanup (GenericHash.cpp:105)
  > #8  NetworkInterface::cleanup (NetworkInterface.cpp:3746)
  > #9  LLVMFuzzerTestOneInput (fuzz_dissect_packet.cpp:203)
  > #10 ExecuteCallback (FuzzerLoop.cpp:611)
  > #11 RunOneTest (FuzzerDriver.cpp:324)
    ... 2 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
