## Core triage: pcre2_fuzzer, SIGSEGV, 1 thread
Fault address: 0x5b

### Most likely cause
- **Null pointer:** SIGSEGV reading 0x5b in `pcre2_match_8 (pcre2_match.c:6298)`.

Your modules (have debug info): pcre2_fuzzer

### Stack of thread 1 (LWP 3764), which got the signal
  > #0  pcre2_match_8 (pcre2_match.c:6298)
    #1  ?? (0xffffffffffffffff, no module)
    #2  ?? (0xffffffffffffffff, no module)
    #3  ?? (0xffffffffffffffff, no module)
    #4  ?? (0xffffffffffffffff, no module)
    #5  ?? (0xffffffffffffffff, no module)
    #6  ?? (0xffffffffffffffff, no module)
    #7  ?? (0xffffffffffffffff, no module)
    #8  ?? (0xffffffffffffffff, no module)
    #9  ?? (0xffffffffffffffff, no module)
    #10 ?? (0xffffffffffffffff, no module)
    #11 ?? (0xffffffffffffffff, no module)
    ... 28 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
