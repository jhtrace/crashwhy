## Core triage: color_conversion_fuzzer, SIGABRT, 1 thread
glibc said: "color_conversion_fuzzer: /src/libheif/fuzzing/color_conversion_fuzzer.cc:101: bool read_plane_interleaved(BitstreamRange *, std::shared_ptr<HeifPixelImage>, heif_channel, int, int, int, int): Assertion `stream->read(plane, width * comps)' failed."

### Most likely cause
- **Assertion failed:** color_conversion_fuzzer: /src/libheif/fuzzing/color_conversion_fuzzer.cc:101: bool read_plane_interleaved(BitstreamRange *, std::shared_ptr<HeifPixelImage>, heif_channel, int, int, int, int): Assertion `stream->read(plane, width * comps)' failed. (in ?).

Your modules (have debug info): librt.so.1
Other vendors' modules (no debug info): color_conversion_fuzzer

### Stack of thread 1 (LWP 7904), which got the signal
    #0  ?? (0xf449f1ec, no module)
    #1  libc.so.6!raise
    #2  libc.so.6!abort
    #3  libc.so.6+0xeb
    #4  libc.so.6!__assert_fail
    #5  color_conversion_fuzzer!read_plane_interleaved
    #6  color_conversion_fuzzer!test
    #7  color_conversion_fuzzer!LLVMFuzzerTestOneInput
    #8  color_conversion_fuzzer!ExecuteCallback
    #9  color_conversion_fuzzer!RunOneTest
    #10 color_conversion_fuzzer!FuzzerDriver
    #11 color_conversion_fuzzer!main

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
