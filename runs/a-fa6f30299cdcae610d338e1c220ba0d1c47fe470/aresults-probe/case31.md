## Core triage: fuzz_srcfiles, SIGABRT, 1 thread
glibc said: "free(): double free detected in tcache 2"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): double free detected in tcache 2") in `_dwarf_read_line_table_header (dwarf_line_table_reader_common.h:996)`, which frees the block at 0x16cef3f0. Its header's size field is 0xd1. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): fuzz_srcfiles

### Stack of thread 1 (LWP 4391), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x7493d
  > #5  _dwarf_read_line_table_header (dwarf_line_table_reader_common.h:996)
  > #6  _dwarf_internal_srclines (dwarf_line.c:826)
  > #7  dwarf_srclines_b (dwarf_line.c:1088)
  > #8  exampled (fuzz_srcfiles.c:123)
  > #9  LLVMFuzzerTestOneInput (fuzz_srcfiles.c:78)
  > #10 ExecuteCallback (FuzzerLoop.cpp:611)
  > #11 RunOneTest (FuzzerDriver.cpp:324)
    ... 2 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
