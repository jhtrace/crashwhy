## Core triage: broker_fuzz_test_config, SIGABRT, 1 thread
glibc said: "free(): invalid pointer"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): invalid pointer") in `mosquitto__free (memory_mosq.c:80)`, which frees the block at 0x2002f1e8. Its header's size field is 0x0 (not a valid size). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): broker_fuzz_test_config

### Stack of thread 1 (LWP 621), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x744fc
  > #5  mosquitto__free (memory_mosq.c:80)
  > #6  config__bridge_cleanup (conf.c:442)
  > #7  config__cleanup (conf.c:414)
  > #8  mosquitto_fuzz_main (mosquitto.c:359)
  > #9  run_broker (broker_fuzz_test_config.cpp:42)
  > #10 LLVMFuzzerTestOneInput (broker_fuzz_test_config.cpp:62)
  > #11 ExecuteCallback (FuzzerLoop.cpp:611)
    ... 3 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
