## Core triage: affdicfuzzer, SIGABRT, 1 thread
glibc said: "free(): double free detected in tcache 2"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): double free detected in tcache 2") in `HashMgr::~HashMgr (hashmgr.cxx:131)`. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): affdicfuzzer

### Stack of thread 1 (LWP 5125), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x7493d
  > #5  HashMgr::~HashMgr (hashmgr.cxx:131)
  > #6  HunspellImpl::~HunspellImpl (hunspell.cxx:204)
  > #7  Hunspell::~Hunspell (hunspell.cxx:2030)
  > #8  LLVMFuzzerTestOneInput (affdicfuzzer.cxx:69)
  > #9  ExecuteCallback (FuzzerLoop.cpp:611)
  > #10 RunOneTest (FuzzerDriver.cpp:324)
  > #11 FuzzerDriver (FuzzerDriver.cpp:860)
    ... 1 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
