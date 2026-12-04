## Core triage: fuzzerPolygonToCellsExperimental, SIGABRT, 1 thread
glibc said: "munmap_chunk(): invalid pointer"

### Most likely cause
- **Heap corruption detected by glibc** ("munmap_chunk(): invalid pointer") in `iterDestroyPolygonCompact (polyfill.c:598)`. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): fuzzerPolygonToCellsExperimental

### Stack of thread 1 (LWP 223), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x72f1c
  > #5  iterDestroyPolygonCompact (polyfill.c:598)
  > #6  iterStepPolygonCompact
  > #7  iterStepPolygon (polyfill.c:661)
  > #8  polygonToCellsExperimental (polyfill.c:713)
  > #9  run (fuzzerPolygonToCellsExperimental.c:61)
  > #10 LLVMFuzzerTestOneInput (fuzzerPolygonToCellsExperimental.c:97)
  > #11 ExecuteCallback (FuzzerLoop.cpp:614)
    ... 3 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
