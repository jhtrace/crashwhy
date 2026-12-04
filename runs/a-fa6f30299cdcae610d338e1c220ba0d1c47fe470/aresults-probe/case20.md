## Core triage: FuzzShellPosix, SIGILL, 1 thread

### Most likely cause
- **SIGILL** reading 0x667a22 in `ak_verification_failed (Assertions.cpp:71)`.

Your modules (have debug info): FuzzShellPosix

### Stack of thread 1 (LWP 5795), which got the signal
  > #0  ak_verification_failed (Assertions.cpp:71)
  > #1  parse_compound_list (PosixParser.cpp:1328)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
