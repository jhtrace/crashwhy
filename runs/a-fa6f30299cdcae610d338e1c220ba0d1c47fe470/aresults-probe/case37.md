## Core triage: av1_dec_fuzzer, SIGABRT, 52 threads
glibc said: "av1_dec_fuzzer: /src/aom/av1/common/txb_common.h:373: void get_txb_ctx(const BLOCK_SIZE, const TX_SIZE, const int, const ENTROPY_CONTEXT *const, const ENTROPY_CONTEXT *const, TXB_CTX *const): Assertion `sign <= 2' failed."

### Most likely cause
- **Assertion failed:** av1_dec_fuzzer: /src/aom/av1/common/txb_common.h:373: void get_txb_ctx(const BLOCK_SIZE, const TX_SIZE, const int, const ENTROPY_CONTEXT *const, const ENTROPY_CONTEXT *const, TXB_CTX *const): Assertion `sign <= 2' failed. (in get_txb_ctx (txb_common.h:373)).

Your modules (have debug info): av1_dec_fuzzer

### Stack of thread 1 (LWP 1532), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0xf9
    #3  libc.so.6!__assert_fail
  > #4  get_txb_ctx (txb_common.h:373)
  > #5  av1_read_coeffs_txb_facade (decodetxb.c:342)
  > #6  decode_token_recon_block (decodeframe.c:928)
  > #7  decode_partition (decodeframe.c:1328)
  > #8  parse_tile_row_mt (decodeframe.c:3143)
  > #9  row_mt_worker_hook (decodeframe.c:3216)
  > #10 execute (aom_thread.c:163)
  > #11 launch_dec_workers (decodeframe.c:3442)
    ... 15 more

### Other threads
- 50 x waiting on a condition variable in thread_loop (aom_thread.c:69) (threads 2, 4-52)
- 1 x waiting on a condition variable in row_mt_worker_hook (decodeframe.c:3253) (threads 3)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
