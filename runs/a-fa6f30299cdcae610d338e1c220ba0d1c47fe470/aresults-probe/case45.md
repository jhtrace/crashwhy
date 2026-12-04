## Core triage: gtiff_fuzzer, SIGSEGV, 1 thread
Fault address: 0x0

### Most likely cause
- **Null pointer:** SIGSEGV reading 0x0 in `ImagineCitationTranslation (gt_citation.cpp:187)`.

Your modules (have debug info): gtiff_fuzzer

### Stack of thread 1 (LWP 7564), which got the signal
  > #0  ImagineCitationTranslation (gt_citation.cpp:187)
  > #1  SetCitationToSRS (gt_citation.cpp:465)
  > #2  GTIFGetOGISDefn (gt_wkt_srs.cpp:634)
  > #3  GTiffDataset::LookForProjection (geotiff.cpp:11844)
  > #4  GTiffDataset::GetProjectionRef (geotiff.cpp:16823)
  > #5  LLVMFuzzerTestOneInput (gdal_fuzzer.cpp:141)
  > #6  fuzzer::Fuzzer::ExecuteCallback (FuzzerLoop.cpp:458)
  > #7  fuzzer::Fuzzer::RunOne (FuzzerLoop.cpp:397)
  > #8  fuzzer::RunOneTest (FuzzerDriver.cpp:268)
  > #9  fuzzer::FuzzerDriver (FuzzerDriver.cpp:683)
  > #10 main (FuzzerMain.cpp:20)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
