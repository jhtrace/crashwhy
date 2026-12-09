## Kernel triage: MANUALLY_INITIATED_CRASH (0xe2)
Arguments: 00000000`00000000 00000000`00000000 00000000`00000000 00000000`00000000 (minidump)

### A hang dump: the machine was stopped from outside
**This minidump cannot show the hang. Take a kernel memory dump the same way.**

- The machine was stopped on purpose to take this dump; look at what threads were waiting for, not at the bugcheck itself.
- This is a minidump: it holds the one CPU that took the NMI, not the other threads, their stacks or the locks they hold, so it cannot show what hung. Set the machine to write a kernel memory dump (System Properties > Startup and Recovery, or CrashDumpEnabled=2) and take the NMI dump again; then this triage reads the lock owners and waiters.

### Stack (yours marked `>`)
      00 nt!KeBugCheckEx
      01 nt!KdpSendWaitContinue+0x3cd
      02 nt!KdpReportExceptionStateChange+0x110
      03 nt!KdpReport+0xca
      04 nt!KdpTrap+0x1b3
      05 nt!KdTrap+0x2f
      06 nt!KiDispatchException+0x19c
      07 nt!KiExceptionDispatch+0x145
      08 nt!KiBreakpointTrap+0x35b
      09 nt!DbgBreakPointWithStatus+0x1
      0a kdnic!TXTransmitQueuedSends+0x180
      0b kdnic!HandleSend+0x228
      0c kdnic!NdisPoll+0x77
      0d NDIS!NdisPoll::PollDriver+0xdc
      0e NDIS!NdisPoll::EvtPollDriver+0x9
      0f ExecutionContext!PollWorkerEntry+0x9f
      10 ExecutionContext!Dispatcher::EnterDispatcherLockNotHeld<2>+0x244
      11 ExecutionContext!DispatcherThread+0x152
      12 nt!PspSystemThreadStartup+0x5a
      13 nt!KiStartSystemThread+0x34

### Next
Commands that show the evidence: `!analyze -v`.
