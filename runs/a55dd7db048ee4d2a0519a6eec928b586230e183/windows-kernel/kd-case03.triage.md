## Kernel triage: IRQL_NOT_LESS_OR_EQUAL (0xa)
Arguments: ffff8280`b76d5042 00000000`00000002 00000000`00000001 fffff805`5ad62396 (minidump)
Drivers: fabnet (yours: its PDB is here)

### Pageable memory touched at DISPATCH_LEVEL (IRQL 2)
**Fix `fabnet!DrainQueue`: it calls into pageable code while it holds a spin lock.**

- `fabnet!DrainQueue` takes the spin lock `fabnet!g_queueLock` (`KeAcquireSpinLockRaiseToDpc`, fabnet.c:124) and, still holding it, calls `fabnet!LogEvent` (fabnet.c:128). That raises IRQL to DISPATCH_LEVEL for everything it calls.
- `fabnet!LogEvent` (fabnet.c:116) allocates paged pool (`ExAllocatePoolWithTag` with pool type 0x1), which can fault, and a fault cannot be served at DISPATCH_LEVEL.
- Fix: in `fabnet!DrainQueue`, release the lock before that call (copy what you need out first), or make the callee safe at DISPATCH_LEVEL (non-paged pool: `ExAllocatePool2(POOL_FLAG_NON_PAGED, ...)`).

### Stack (yours marked `>`)
      00 nt!KeBugCheckEx
      01 nt!KiBugCheckDispatch+0x69
      02 nt!KiPageFault+0x440
      03 nt!ExAllocateHeapPool+0x2e6
      04 nt!ExAllocatePoolWithTag+0x64
    > 05 fabnet!LogEvent+0x25  [fabnet.c:116]
    > 06 fabnet!DrainQueue+0x32  [fabnet.c:129]
    > 07 fabnet!QueueWorker+0x21  [fabnet.c:138]
      08 nt!PspSystemThreadStartup+0x55
      09 nt!KiStartSystemThread+0x28

### Next
Commands that show the evidence: `uf fabnet!DrainQueue`, `uf fabnet!LogEvent`, `!analyze -v`.
