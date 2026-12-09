## Kernel triage: NMI_HARDWARE_FAILURE (0x80)
Arguments: 00000000`004f4454 00000000`00000010 00000000`00000000 00000000`00000000
Drivers: fabnet (yours: its PDB is here)

### A hang dump: the machine was stopped from outside
**A deadlock between your own locks: two threads take them in opposite orders.**

- Bugcheck 0x80 (NMI_HARDWARE_FAILURE) is what Windows reports for any NMI, including one sent on purpose to dump a machine that stopped responding (a hypervisor's inject-NMI, a server's NMI button or BMC). Its status byte (0x10) has neither the parity error (0x80) nor the I/O check (0x40) bit set, so no hardware reported an error. The CPU that took the NMI and the module `!analyze` names are not the cause; what the other threads were waiting for is.
- Deadlock: thread ffffc504eb6b6040 (`fabnet!StatsWorker`) holds `fabnet!g_statsLock` and waits for `fabnet!g_routeLock` in `fabnet!PublishStats+0x40` (fabnet.c:162); thread ffffc504eb6b3040 (`fabnet!RouteWorker`) holds `fabnet!g_routeLock` and waits for `fabnet!g_statsLock` in `fabnet!UpdateRoutes+0x40` (fabnet.c:150). Neither can go on.
- 4 more threads wait behind them for these locks.
- Fix: take `fabnet!g_routeLock` and `fabnet!g_statsLock` in one fixed order everywhere (or never hold one while taking the other).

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
      09 nt!HalpHpetArmTimer+0x3d
      0a nt!HalpSetTimer+0x150
      0b nt!HalpSetTimerAnyMode+0x2d
      0c nt!HalpVpptUpdatePhysicalTimer+0x10c
      0d nt!HalpVpptAcknowledgeInterrupt+0x133
      0e nt!HalpTimerClockInterrupt+0x35
      0f nt!KiCallInterruptServiceRoutine+0xa0
      10 nt!KiInterruptSubDispatchNoLockNoEtw+0xfa
      11 nt!KiInterruptDispatchNoLockNoEtw+0x37
      12 nt!HalProcessorIdle+0xf
      13 nt!PpmIdleDefaultExecute+0x14
      14 nt!PpmIdleExecuteTransition+0x77c
      15 nt!PoIdle+0x3c6
      16 nt!KiIdleLoop+0x54

### Next
Commands that show the evidence: `!thread ffffc504eb6b6040`, `!thread ffffc504eb6b3040`, `!locks`, `!analyze -v`.
