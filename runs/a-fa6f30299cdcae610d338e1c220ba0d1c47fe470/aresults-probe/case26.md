## Core triage: VC5DecompressorFuzzer, SIGABRT, 1 thread
glibc said: "*** Error in `/out/VC5DecompressorFuzzer': double free or corruption (out): 0x000000003fdd9820 ***"

### Most likely cause
- **Heap corruption detected by glibc** ("*** Error in `/out/VC5DecompressorFuzzer': double free or corruption (out): 0x000000003fdd9820 ***") in `std::__1::__libcpp_deallocate (new:277)`, which frees the block at 0x3fdd9820. Its header's size field is 0xa81 (not a valid size). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): VC5DecompressorFuzzer

### Stack of thread 1 (LWP 3312), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x57f3a
    #3  libc.so.6+0x60aca
    #4  libc.so.6!free
  > #5  std::__1::__libcpp_deallocate (new:277)
  > #6  std::__1::allocator<short>::deallocate (memory:1803)
  > #7  std::__1::allocator_traits<std::__1::allocator<short> >::deallocate (memory:1557)
  > #8  std::__1::__vector_base<short, std::__1::allocator<short> >::~__vector_base (vector:460)
  > #9  std::__1::vector<short, std::__1::allocator<short> >::~vector (vector:551)
  > #10 rawspeed::VC5Decompressor::Wavelet::AbstractBand::~AbstractBand (VC5Decompressor.h:123)
  > #11 rawspeed::VC5Decompressor::Wavelet::AbstractDecodeableBand::~AbstractDecodeableBand (VC5Decompressor.h:137)
    ... 13 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
