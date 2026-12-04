warning: (Internal error: pc 0x4347e5 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x4326e0 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x4347e5 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x4347e5 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x4347e5 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x4347e5 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x4347e5 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x4347e5 in read in CU, but not in symtab.)
## Core triage: arrow-ipc-file-fuzz, SIGABRT, 1 thread
glibc said: "double free or corruption (fasttop)"

### Most likely cause
- **Heap corruption detected by glibc** ("double free or corruption (fasttop)") in `std::__1::__libcpp_operator_delete<void*> (new:245)`. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): arrow-ipc-file-fuzz

### Stack of thread 1 (LWP 1961), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6adbe
    #3  libc.so.6+0x72e4c
    #4  libc.so.6+0x747b5
  > #5  std::__1::__libcpp_operator_delete<void*> (new:245)
  > #6  std::__1::__do_deallocate_handle_size<> (new:269)
  > #7  std::__1::__libcpp_deallocate (new:279)
  > #8  std::__1::allocator<arrow:: (memory:849)
  > #9  std::__1::allocator_traits<std::__1::allocator<arrow:: (allocator_traits.h:280)
  > #10 std::__1::__vector_base<arrow:: (vector:466)
  > #11 std::__1::vector<arrow:: (vector:557)
    ... 4 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
