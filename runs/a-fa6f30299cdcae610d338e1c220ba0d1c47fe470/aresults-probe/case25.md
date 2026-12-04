## Core triage: fuzz_mapper, SIGABRT, 1 thread

- abort() was called on purpose by `std::__1::__libcpp_operator_new[abi:ne180100]<unsigned long> (new:271)`. If it is a watchdog, the stall is in the other threads.

Your modules (have debug info): fuzz_mapper

### Stack of thread 1 (LWP 642), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x72caa
    #3  libc.so.6+0x7530f
    #4  libc.so.6+0x76163
    #5  libc.so.6!malloc
    #6  ?? (0x562ebf27ffe4, no module)
  > #7  std::__1::__libcpp_operator_new[abi:ne180100]<unsigned long> (new:271)
  > #8  std::__1::__libcpp_allocate[abi:ne180100] (new:295)
  > #9  std::__1::allocator<char>::allocate[abi:ne180100] (allocator.h:125)
  > #10 std::__1::__allocate_at_least[abi:ne180100]<std::__1::allocator<char> > (allocate_at_least.h:55)
  > #11 std::__1::basic_string<char, std::__1::char_traits<char>, std::__1::allocator<char> >::__init (string:2212)
    ... 14 more

### Next
- thread apply all bt
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
