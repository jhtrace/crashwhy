## Core triage: pdf_fuzzer, SIGABRT, 1 thread
glibc said: "free(): invalid next size (normal)"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): invalid next size (normal)") in `fz_free (memory.c:173)`, which frees the block at 0x0. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): pdf_fuzzer

### Stack of thread 1 (LWP 1908), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x7480c
  > #5  fz_free (memory.c:173)
  > #6  pdf_run_page_contents_with_usage_imp (pdf-run.c:215)
  > #7  pdf_run_page_contents_with_usage (pdf-run.c:236)
  > #8  fz_run_page_contents (document.c:942)
  > #9  fz_run_page (document.c:992)
  > #10 fz_new_pixmap_from_page_with_separations (util.c:226)
  > #11 fz_new_pixmap_from_page_number_with_separations (util.c:256)
    ... 5 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
