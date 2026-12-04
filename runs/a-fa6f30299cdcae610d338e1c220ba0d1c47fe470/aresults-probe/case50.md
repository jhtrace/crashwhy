## Core triage: assimp_fuzzer, SIGABRT, 1 thread
glibc said: "free(): invalid pointer"

### Most likely cause
- **Heap corruption detected by glibc** ("free(): invalid pointer") in `Assimp::FBX::Scope::Scope (FBXParser.cpp:214)`, which frees the block at 0xec23110. Its header's size field is 0x0 (not a valid size). glibc checks a block only when it is freed or reused, so the code that broke it ran earlier.

Your modules (have debug info): assimp_fuzzer

### Stack of thread 1 (LWP 623), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0x6ac3e
    #3  libc.so.6+0x72ccc
    #4  libc.so.6+0x744fc
  > #5  Assimp::FBX::Scope::Scope (FBXParser.cpp:214)
  > #6  Assimp::FBX::Element::Element (FBXParser.cpp:152)
  > #7  Assimp::FBX::Scope::Scope (FBXParser.cpp:205)
  > #8  Assimp::FBX::Parser::Parser (FBXParser.cpp:237)
  > #9  Assimp::FBXImporter::InternReadFile (FBXImporter.cpp:167)
  > #10 Assimp::BaseImporter::ReadFile (BaseImporter.cpp:110)
  > #11 Assimp::Importer::ReadFile (Importer.cpp:723)
    ... 6 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
