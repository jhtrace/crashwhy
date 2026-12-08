## Thread triage: 4 threads, 2 groups, 3 idle
Your modules (frames marked `>`): fuzzerPolygonToCellsExperimental
- fuzzerPolygonToCellsExperimental: built Fri Dec  4 04:39:06 2026 (6B1243EA), D:\wout\bin\372515086\fuzzerPolygonToCellsExperimental.exe

### Event: Access violation (c0000005) on thread 0 (tid 11f4)
- It tried to write address 0000027fed46e000.
- Nothing readable was there when it crashed: memory already freed (use after free), a pointer never set, or a corrupted one.
Stack at the exception (`.ecxr`), with the variables of your frames:
  > fuzzerPolygonToCellsExperimental!polygonToCellsExperimental  (D:\wout\work\h3-372515086\src\h3lib\lib\polyfill.c:720)
        int res = 0n0
        unsigned int64 * out = 0x0000027f`ed46dfe0
        int64 i = 0n4
        struct IterCellsPolygon iter = struct IterCellsPolygon
  > fuzzerPolygonToCellsExperimental!run  (D:\wout\work\h3-372515086\src\apps\fuzzers\fuzzerPolygonToCellsExperimental.c:61)
        int64 sz = 0n3
        unsigned int64 * out = 0x0000027f`ed46dfe0
  > fuzzerPolygonToCellsExperimental!LLVMFuzzerTestOneInput  (D:\wout\work\h3-372515086\src\apps\fuzzers\fuzzerPolygonToCellsExperimental.c:97)
        struct GeoPolygon geoPolygon = struct GeoPolygon
        unsigned int flags = 2
  > fuzzerPolygonToCellsExperimental!main  (D:\wout\bin\372515086\driver.c:21)
  > fuzzerPolygonToCellsExperimental!invoke_main  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:78)
  > fuzzerPolygonToCellsExperimental!__scrt_common_main_seh  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:288)
    kernel32!BaseThreadInitThunk
    ntdll!RtlUserThreadStart

### Threads worth a look, most suspicious first
None beyond the event thread: every other thread is idle or in an ordinary wait.

### Idle, collapsed
- 3 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-3)

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
