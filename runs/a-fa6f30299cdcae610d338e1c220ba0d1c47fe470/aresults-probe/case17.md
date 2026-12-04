## Core triage: client, SIGABRT, 1 thread

- abort() was called on purpose by `OPENSSL_die (cryptlib.c:421)`. If it is a watchdog, the stall is in the other threads.

Your modules (have debug info): client

### Stack of thread 1 (LWP 11494), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
  > #2  OPENSSL_die (cryptlib.c:421)
  > #3  DH_free (dh_lib.c:132)
  > #4  evp_pkey_free_it (p_lib.c:878)
  > #5  EVP_PKEY_free (p_lib.c:901)
  > #6  tls_process_ske_dhe (statem_clnt.c:2180)
  > #7  tls_process_key_exchange (statem_clnt.c:2288)
  > #8  read_state_machine (statem.c:637)
  > #9  state_machine (statem.c:435)
  > #10 FuzzerTestOneInput (client.c:84)
  > #11 fuzzer::Fuzzer::ExecuteCallback (FuzzerLoop.cpp:556)
    ... 3 more

### Next
- thread apply all bt
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
