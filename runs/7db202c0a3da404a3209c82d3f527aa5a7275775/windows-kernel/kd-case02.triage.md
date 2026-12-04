## Kernel triage: PAGE_FAULT_IN_NONPAGED_AREA (0x50)
Arguments: ffff9781`d55b4000 00000000`00000000 fffff800`10a11020 00000000`00000000
Drivers: fabnet (yours: its PDB is here), contosoflt (another vendor's: no PDB)

### contosoflt faulted on an address your driver handed it
**Fix `fabnet!ResetRing`: after it unmaps `fabnet!g_ring`, `fabnet!InspectRing` still hands the old address to contosoflt.**

- `contosoflt!Flt_Inspect+0x10` in contosoflt (another vendor's driver: no PDB) faulted reading ffff9781`d55b4000, which is not mapped (`!pte`: not valid). Your `fabnet!InspectRing` (fabnet.c:225) passed it as argument 1, loaded from `fabnet!g_ring`. contosoflt only used what it was given.
- `fabnet!ResetRing` (fabnet.c:218) passes `fabnet!g_ring` to `MmUnmapLockedPages` (unmaps it) and does not clear `fabnet!g_ring` afterwards.
- `fabnet!g_ring` is set in `fabnet!MapRing` (fabnet.c:214).
- Fix: clear `fabnet!g_ring` when it is released, and make `fabnet!InspectRing` check it (or stop that thread first, then release). Synchronize the two if they run on different threads. contosoflt is not the place to fix.

### Stack (yours marked `>`)
      00 nt!KeBugCheckEx
      01 nt!MiSystemFault+0xa77
      02 nt!MmAccessFault+0x2ee
      03 nt!KiPageFault+0x335
      04 contosoflt!Flt_Inspect+0x10
    > 05 fabnet!InspectRing+0x22  [fabnet.c:228]
    > 06 fabnet!Inspector+0x9  [fabnet.c:236]
      07 nt!PspSystemThreadStartup+0x55
      08 nt!KiStartSystemThread+0x28

### Next
Commands that show the evidence: `!pte ffff9781`d55b4000`, `uf fabnet!InspectRing`, `!analyze -v`.
