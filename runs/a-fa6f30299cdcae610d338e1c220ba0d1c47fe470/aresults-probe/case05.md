## Core triage: fuzz-eval, SIGABRT, 1 thread
glibc said: "free(): double free detected in tcache 2"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): double free detected in tcache 2") in `LLVMFuzzerTestOneInput (fuzz-eval.C:37)`. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): fuzz-eval

### Stack of thread 1 (LWP 2331), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x7493d
  > #5  __gnu_cxx::new_allocator<char>::deallocate (new_allocator.h:139)
  > #6  std::allocator_traits<std::allocator<char> >::deallocate (alloc_traits.h:492)
  > #7  std::__cxx11::basic_string<char, std::char_traits<char>, std::allocator<char> >::_M_destroy (basic_string.h:245)
  > #8  std::__cxx11::basic_string<char, std::char_traits<char>, std::allocator<char> >::_M_dispose (basic_string.h:240)
  > #9  std::__cxx11::basic_string<char, std::char_traits<char>, std::allocator<char> >::~basic_string (basic_string.h:671)
  > #10 LLVMFuzzerTestOneInput (fuzz-eval.C:37)
  > #11 ExecuteCallback (FuzzerLoop.cpp:611)
    ... 3 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
