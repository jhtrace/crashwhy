## Core triage: xslt, SIGABRT, 1 thread
glibc said: "free(): double free detected in tcache 2"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): double free detected in tcache 2") in `xmlHashDefaultDeallocator (hash.c:378)`, which frees the block at 0x66e1470. Its header's size field is 0x151. glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): xslt

### Stack of thread 1 (LWP 9040), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x7493d
  > #5  xmlHashDefaultDeallocator (hash.c:378)
  > #6  xmlHashFree (hash.c:345)
  > #7  xmlFreeParserCtxt (parserInternals.c:1837)
  > #8  xsltDocDefaultLoaderFunc (documents.c:102)
  > #9  xsltParseStylesheetImport (imports.c:123)
  > #10 xsltParseStylesheetTop (xslt.c:6132)
  > #11 xsltParseStylesheetProcess (xslt.c:6463)
    ... 7 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
