## Kernel triage: NMI_HARDWARE_FAILURE (0x80)
Arguments: 00000000`004f4454 00000000`00000010 00000000`00000000 00000000`00000000

### A hang dump: the machine was stopped from outside
**No lock cycle: look at the threads blocked in your driver (`!stacks 2 <driver>`).**

- Bugcheck 0x80 (NMI_HARDWARE_FAILURE) is what Windows reports for any NMI, including one sent on purpose to dump a machine that stopped responding (a hypervisor's inject-NMI, a server's NMI button or BMC). Its status byte (0x10) has neither the parity error (0x80) nor the I/O check (0x40) bit set, so no hardware reported an error. The CPU that took the NMI and the module `!analyze` names are not the cause; what the other threads were waiting for is.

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
Commands that show the evidence: `!locks`, `!running -it`, `!analyze -v`.
