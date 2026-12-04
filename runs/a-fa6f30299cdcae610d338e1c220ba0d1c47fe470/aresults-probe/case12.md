## Core triage: ssh2_client_fuzzer, SIGABRT, 1 thread
glibc said: "free(): double free detected in tcache 2"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): double free detected in tcache 2") in `libssh2_default_free (session.c:86)`, which frees the block at 0xf554ed0. Its header's size field is 0x41. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): ssh2_client_fuzzer

### Stack of thread 1 (LWP 4804), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x7493d
  > #5  libssh2_default_free (session.c:86)
  > #6  diffie_hellman_sha_algo (kex.c:387)
  > #7  kex_method_diffie_hellman_group14_key_exchange (kex.c:1067)
  > #8  kex_method_diffie_hellman_group14_sha1_key_exchange (kex.c:1094)
  > #9  _libssh2_kex_exchange (kex.c:3941)
  > #10 _libssh2_packet_add (packet.c:1387)
  > #11 fullpacket (transport.c:319)
    ... 12 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
