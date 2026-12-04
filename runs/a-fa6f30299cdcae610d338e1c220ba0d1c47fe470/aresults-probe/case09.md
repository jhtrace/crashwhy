## Core triage: fuzz_pkcs15init, SIGABRT, 1 thread
glibc said: "free(): invalid next size (fast)"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): invalid next size (fast)") in `pgp_free_blob (card-openpgp.c:1144)`. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): fuzz_pkcs15init

### Stack of thread 1 (LWP 20341), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x7457c
  > #5  pgp_free_blob (card-openpgp.c:1144)
  > #6  pgp_free_blobs (card-openpgp.c:1165)
  > #7  pgp_free_blobs (card-openpgp.c:1162)
  > #8  pgp_free_blobs (card-openpgp.c:1162)
  > #9  pgp_finish (card-openpgp.c:951)
  > #10 sc_disconnect_card (card.c:417)
  > #11 LLVMFuzzerTestOneInput (fuzz_pkcs15init.c:364)
    ... 4 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
