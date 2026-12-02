## Kernel triage: PAGE_FAULT_IN_NONPAGED_AREA (0x50)
Arguments: ffff80f9`000019b0 00000000`00000000 fffff801`14565d64 00000000`00000002
Drivers: fabnet (yours: its PDB is here)

### A pool block's header was overwritten before it was freed
**Find who overruns the block in front of the freed one.**

- `fabnet!TrimCache` (fabnet.c:98) frees ffffc002`423173c0 (from `fabnet!g_meta+0x10`, tag 'FMet'), but the 16-byte pool header in front of it holds `0000000000000...` instead of its tag, so the free walks bad pointers and faults. The free is where the damage was found, not where it was done.

### Stack (yours marked `>`)
      00 nt!KeBugCheckEx
      01 nt!MiSystemFault+0xa07
      02 nt!MmAccessFault+0x2ee
      03 nt!KiPageFault+0x335
      04 nt!ExFreeHeapPool+0x1c4
      05 nt!ExFreePool+0x9
    > 06 fabnet!TrimCache+0x2e  [fabnet.c:99]
    > 07 fabnet!CacheJanitor+0x21  [fabnet.c:107]
      08 nt!PspSystemThreadStartup+0x55
      09 nt!KiStartSystemThread+0x28

### Next
Commands that show the evidence: `!pool ffffc002`423173c0`, `db ffffc002`42317350 Lb0`, `!analyze -v`.
