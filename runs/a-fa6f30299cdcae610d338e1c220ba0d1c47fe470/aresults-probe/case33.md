## Core triage: cryptofuzz-relic, SIGABRT, 1 thread

- abort() was called on purpose by `bn_grow (relic_bn_mem.c:115)`. If it is a watchdog, the stall is in the other threads.

Your modules (have debug info): cryptofuzz-relic

### Stack of thread 1 (LWP 1803), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x5da48
    #3  libc.so.6+0x5dd03
    #4  libc.so.6!realloc
  > #5  bn_grow (relic_bn_mem.c:115)
  > #6  bn_copy (relic_bn_util.c:54)
  > #7  bn_sqr_comba (relic_bn_sqr.c:212)
  > #8  bn_sqr_karat_imp (relic_bn_sqr.c:94)
  > #9  bn_sqr_karat (relic_bn_sqr.c:226)
  > #10 cryptofuzz::module::relic_bignum::Sqr::Run (bn_ops.cpp:96)
  > #11 cryptofuzz::module::relic::OpBignumCalc (module.cpp:381)
    ... 8 more

### Next
- thread apply all bt
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
