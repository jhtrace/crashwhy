## Core triage: h2o-fuzzer-http2, SIGSEGV, 3 threads
Fault address: 0x0

### Most likely cause
- **Call into code that is gone:** `handle_data_frame (connection.c:636)` called 0x0, which is in no loaded module. The address was read from `data_start`. `dlfcn_globallookup`, `dlfcn_load`, `dlfcn_unload` calls dlclose(): the library is unloaded while an entry that points into it is still registered. Remove the entry (unregister) before dlclose(), from the library's shutdown code.

Your modules (have debug info): h2o-fuzzer-http2

### Stack of thread 1 (LWP 1327), which got the signal
    #0  ?? (0x0, no module)
  > #1  handle_data_frame (connection.c:636)
  > #2  expect_default (connection.c:943)
  > #3  parse_input (connection.c:979)
  > #4  on_read (connection.c:1007)
  > #5  read_on_ready (evloop.c.h:235)
  > #6  run_socket (evloop.c.h:495)
  > #7  run_pending (evloop.c.h:533)
  > #8  h2o_evloop_run (evloop.c.h:578)
  > #9  LLVMFuzzerTestOneInput (driver.cc:395)
  > #10 fuzzer::Fuzzer::ExecuteCallback (FuzzerLoop.cpp:460)
  > #11 fuzzer::Fuzzer::RunOne (FuzzerLoop.cpp:399)
    ... 3 more

### Other threads
- 1 x blocked in a system call (I/O or wait) in writer_thread (driver.cc:248) (threads 2)
- 1 x blocked in a system call (I/O or wait) in upstream_thread (driver.cc:189) (threads 3)

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
