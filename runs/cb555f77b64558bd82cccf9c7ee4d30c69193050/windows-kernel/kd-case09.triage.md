## Kernel triage: NMI_HARDWARE_FAILURE (0x80)
Arguments: 00000000`004f4454 00000000`00000010 00000000`00000000 00000000`00000000 (minidump)

### A hang dump: the machine was stopped from outside
**This minidump cannot show the hang. Take a kernel memory dump the same way.**

- Bugcheck 0x80 (NMI_HARDWARE_FAILURE) is what Windows reports for any NMI, including one sent on purpose to dump a machine that stopped responding (a hypervisor's inject-NMI, a server's NMI button or BMC). Its status byte (0x10) has neither the parity error (0x80) nor the I/O check (0x40) bit set, so no hardware reported an error. The CPU that took the NMI and the module `!analyze` names are not the cause; what the other threads were waiting for is.
- This is a minidump: it holds the one CPU that took the NMI, not the other threads, their stacks or the locks they hold, so it cannot show what hung. Set the machine to write a kernel memory dump (System Properties > Startup and Recovery, or CrashDumpEnabled=2) and take the NMI dump again; then this triage reads the lock owners and waiters.

### Stack (yours marked `>`)
      00 nt!KeBugCheckEx
      01 nt!HalBugCheckSystem+0x90
      02 PSHED!PshedBugCheckSystem+0x10
      03 nt!WheaReportHwError+0x393
      04 nt!HalHandleNMI+0x14a
      05 nt!KiProcessNMI+0x1f5a4e
      06 nt!KxNmiInterrupt+0x82
      07 nt!KiNmiInterrupt+0x243
      08 nt!HalpHpetSetMatchValue+0x11a

### Next
Commands that show the evidence: `!analyze -v`.
