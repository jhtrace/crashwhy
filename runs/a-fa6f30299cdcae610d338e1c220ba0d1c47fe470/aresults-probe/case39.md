## Core triage: xslt, SIGABRT, 1 thread
glibc said: "munmap_chunk(): invalid pointer"

### Most likely cause
- **Heap corruption detected by glibc** ("munmap_chunk(): invalid pointer") in `xmlFreeNodeList (tree.c:3733)`, which frees the block at 0x31807e04. Its header's size field is 0x746e656d6d6f63 (not a valid size). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): xslt

### Stack of thread 1 (LWP 9488), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac6e
    #3  libc.so.6+0x72cfc
    #4  libc.so.6+0x72f4c
  > #5  xmlFreeNodeList (tree.c:3733)
  > #6  xmlFreeEntity (entities.c:130)
  > #7  xmlFreeEntityWrapper (entities.c:958)
  > #8  xmlHashFree (hash.c:341)
  > #9  xmlFreeEntitiesTable (entities.c:969)
  > #10 xmlFreeDtd (tree.c:1143)
  > #11 xmlFreeDoc (tree.c:1247)
    ... 9 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
