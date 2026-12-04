warning: (Internal error: pc 0x43fe73 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43fd50 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43fe73 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43fe73 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43fe73 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43124d in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43fe73 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43fe73 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43fe73 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43124d in read in CU, but not in symtab.)
warning: (Internal error: pc 0x42ed00 in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43124d in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43124d in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43124d in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43124d in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43124d in read in CU, but not in symtab.)
warning: (Internal error: pc 0x43124d in read in CU, but not in symtab.)
## Core triage: ply_reader_fuzzer, SIGABRT, 1 thread
glibc said: "free(): invalid pointer"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): invalid pointer") in `std::__1::__shared_weak_count::__release_shared (shared_ptr.h:217)`, which frees the block at 0x3c281650. Its header's size field is 0x0 (not a valid size). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): ply_reader_fuzzer

### Stack of thread 1 (LWP 382), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6adbe
    #3  libc.so.6+0x72e4c
    #4  libc.so.6+0x7467c
  > #5  std::__1::__shared_weak_count::__release_shared (shared_ptr.h:217)
  > #6  std::__1::shared_ptr<pcl::io::ply::ply_parser::property>::~shared_ptr (shared_ptr.h:956)
  > #7  std::__1::allocator<std::__1::shared_ptr<pcl::io::ply::ply_parser::property> >::destroy (allocator.h:156)
  > #8  std::__1::allocator_traits<std::__1::allocator<std::__1::shared_ptr<pcl::io::ply::ply_parser::property> > >::destroy<std::__1::shared_ptr<pcl::io::ply::ply_parser::property>, void> (allocator_traits.h:309)
  > #9  std::__1::__vector_base<std::__1::shared_ptr<pcl::io::ply::ply_parser::property>, std::__1::allocator<std::__1::shared_ptr<pcl::io::ply::ply_parser::property> > >::__destruct_at_end (vector:450)
  > #10 std::__1::__vector_base<std::__1::shared_ptr<pcl::io::ply::ply_parser::property>, std::__1::allocator<std::__1::shared_ptr<pcl::io::ply::ply_parser::property> > >::clear (vector:374)
  > #11 std::__1::__vector_base<std::__1::shared_ptr<pcl::io::ply::ply_parser::property>, std::__1::allocator<std::__1::shared_ptr<pcl::io::ply::ply_parser::property> > >::~__vector_base (vector:487)
    ... 23 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
