## Kernel triage: PAGE_FAULT_IN_NONPAGED_AREA (0x50)
Arguments: ffff80f9`000019b0 00000000`00000000 fffff801`14565d64 00000000`00000002 (minidump)
Drivers: WDFLDR (yours: its PDB is here), Wdf01000 (yours: its PDB is here), fabnet (yours: its PDB is here)

### A pool block's header was overwritten before it was freed
**Fix the copy that overruns the block in front of the freed one (below), not the free.**

- `fabnet!TrimCache` (fabnet.c:98) frees ffffc002`423173c0 (from `fabnet!g_meta+0x10`, tag 'FMet'), but the 16-byte pool header in front of it holds `0000000000000...` instead of its tag, so the free walks bad pointers and faults. The free is where the damage was found, not where it was done.
- The text in that header continues the block in front of it, which starts at ffffc002`42317370 and holds 0x40 bytes: `FABNET-RX-FRAME:SENSOR-0042-TEMPERATURE-READING-21.5C-OK-00000000000000000000` is 78 bytes with its terminator, 14 past the end of that block. Its own header is text too, so the same overrun happened to the block before it: every block of this kind overruns its neighbour.
- That text is `fabnet!g_banner` in fabnet: `fabnet!ReceiveThread` (fabnet.c:89) passes it as argument 2 to `fabnet!BuildFrame`. Read that callee: it copies the text into the block without bounding it to the block's size.
- Fix: bound that copy to the block's size (0x40 bytes here) or allocate for the longest text. Driver Verifier with special pool on your driver stops at the overrunning write itself.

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
Commands that show the evidence: `!pool ffffc002`423173c0`, `db ffffc002`423172c0 L110`, `!analyze -v`.
