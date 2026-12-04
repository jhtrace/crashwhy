## Core triage: ncp-uart-received-fuzzer, SIGABRT, 1 thread
glibc said: "ncp-uart-received-fuzzer: common/message.cpp:597: int ot::Message::Write(uint16_t, uint16_t, const void *): Assertion `aOffset + aLength <= GetLength()' failed."

### Most likely cause
- **Assertion failed:** ncp-uart-received-fuzzer: common/message.cpp:597: int ot::Message::Write(uint16_t, uint16_t, const void *): Assertion `aOffset + aLength <= GetLength()' failed. (in ot::Message::Write (message.cpp:597)).

Your modules (have debug info): ncp-uart-received-fuzzer

### Stack of thread 1 (LWP 8798), which got the signal
    #0  libc.so.6!raise
    #1  libc.so.6!abort
    #2  libc.so.6+0xe337
    #3  libc.so.6!__assert_fail
  > #4  ot::Message::Write (message.cpp:597)
  > #5  ot::Ip6::Ip6::RemoveMplOption (ip6.cpp:425)
  > #6  ot::Ip6::Ip6::ProcessReceiveCallback (ip6.cpp:773)
  > #7  ot::Ip6::Ip6::HandleDatagram (ip6.cpp:929)
  > #8  ot::Ip6::Ip6::HandleSendQueue (ip6.cpp:545)
  > #9  ot::TaskletScheduler::ProcessQueuedTasklets (tasklet.cpp:113)
  > #10 LLVMFuzzerTestOneInput (ncp_uart_received.cpp:76)
  > #11 ExecuteCallback (FuzzerLoop.cpp:529)
    ... 3 more

### Next
- thread 1, then `frame N` and `info locals` on your frames
- `thread apply all bt` for every stack, `info sharedlibrary` for the modules
