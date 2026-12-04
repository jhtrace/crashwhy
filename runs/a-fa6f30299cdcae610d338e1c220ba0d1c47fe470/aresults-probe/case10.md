## Core triage: core_fuzzer, SIGABRT, 4 threads
glibc said: "free(): invalid pointer"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): invalid pointer") in `cv::Mat::deallocate (matrix.cpp:739)`, which frees the block at 0x5631dac1bb60. Its header's size field is 0x21. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): core_fuzzer

### Stack of thread 1 (LWP 10942), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x744fc
  > #5  cv::Mat::deallocate (matrix.cpp:739)
  > #6  cv::Mat::release (matrix.cpp:550)
  > #7  cv::Mat::~Mat (matrix.cpp:479)
  > #8  cv::Mat::copyTo (copy.cpp:369)
  > #9  cv::PngDecoder::readData (grfmt_png.cpp:445)
  > #10 cv::imdecode_ (loadsave.cpp:1080)
  > #11 cv::imdecode (loadsave.cpp:1125)
    ... 6 more

### Other threads
- 3 x thread in std::__1::__libcpp_thread_yield[abi:ne180100] (__threading_support:337) (threads 2-4)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
