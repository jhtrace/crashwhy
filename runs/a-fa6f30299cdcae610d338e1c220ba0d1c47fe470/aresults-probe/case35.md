## Core triage: croaring_fuzzer_cc, SIGABRT, 1 thread
glibc said: "croaring_fuzzer_cc: /src/croaring_fuzzer_cc.cc:138: int LLVMFuzzerTestOneInput(const uint8_t *, size_t): Assertion `write_buffer == read_buffer' failed."

### Most likely cause
- **Assertion failed:** croaring_fuzzer_cc: /src/croaring_fuzzer_cc.cc:138: int LLVMFuzzerTestOneInput(const uint8_t *, size_t): Assertion `write_buffer == read_buffer' failed. (in LLVMFuzzerTestOneInput (croaring_fuzzer_cc.cc:138)).

Your modules (have debug info): croaring_fuzzer_cc

### Stack of thread 1 (LWP 151), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0xf9
    #3  libc.so.6!__assert_fail
  > #4  LLVMFuzzerTestOneInput (croaring_fuzzer_cc.cc:138)
  > #5  ExecuteCallback (FuzzerLoop.cpp:611)
  > #6  RunOneTest (FuzzerDriver.cpp:324)
  > #7  FuzzerDriver (FuzzerDriver.cpp:860)
  > #8  main (FuzzerMain.cpp:20)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
