## Kernel triage: PAGE_FAULT_IN_NONPAGED_AREA (0x50)
Arguments: fffff801`43f31910 00000000`00000010 fffff801`43f31910 00000000`00000000 (minidump)
Drivers: fabnet (yours: its PDB is here)

### The CPU jumped to fffff801`43f31910, which is in no module
**Not a bug in your source: the code in memory changed after it was loaded. Look at the machine (memory test) before the code.**

- `fabnet!ComputeFee` (fabnet.c:260) calls `fffff801`43f31910` there, and that target is `fabnet!RateFor` (fffff801`43b31910) with one bit flipped (0x400000). A compiler or linker does not make a call that lands one bit away from a function; a changed bit in the loaded code does.
- This minidump cannot compare the whole code section with the file (`!chkimg` needs it), but the call above is the copy in memory, and the file's own call goes to the function it names.
- Fix: nothing in the source of this call. Run a memory test on that machine (Windows Memory Diagnostic or MemTest86) and check whether other dumps from it crash in unrelated places. If something on the machine writes into loaded driver code, `!chkimg` on its other dumps shows it too.

### Stack (yours marked `>`)
      00 nt!KeBugCheckEx
      01 nt!MiSystemFault+0xa77
      02 nt!MmAccessFault+0x2ee
      03 nt!KiPageFault+0x335
      04 0xfffff801`43f31910
    > 05 fabnet!ComputeFee+0xf  [fabnet.c:261]
    > 06 fabnet!Billing+0x2d  [fabnet.c:270]
      07 nt!PspSystemThreadStartup+0x55
      08 nt!KiStartSystemThread+0x28

### Next
Commands that show the evidence: `!chkimg -d -v fabnet`, `u fabnet!ComputeFee`, `!analyze -v`.
