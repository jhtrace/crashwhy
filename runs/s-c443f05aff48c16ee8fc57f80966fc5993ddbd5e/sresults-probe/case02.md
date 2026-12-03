## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: CPU: 0 PID: 395 at fs/hfsplus/bnode.c:633 hfsplus_bnode_create+0x68/0x240 [hfsplus]`
Panicking task: `repro` (pid 395)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `hfsplus_bnode_create` at fs/hfsplus/bnode.c:633 fired and panicked the machine (panic_on_warn). Values at the check: in `hfsplus_bnode_create`: num=0; in `hfsplus_bmap_alloc`: off16=248.

Your modules (debug info): hfsplus
Other modules on these stacks (not yours, no debug info): none; 263 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 hfsplus_bnode_create [hfsplus] at bnode.c:633
  #1 hfsplus_bmap_alloc [hfsplus] at btree.c:421
  #2 hfs_bnode_split [hfsplus] at brec.c:245
  #3 hfsplus_brec_insert [hfsplus] at brec.c:100
  #4 hfsplus_create_cat [hfsplus] at catalog.c:308
  #5 hfsplus_mknod [hfsplus] at dir.c:488
  #6 vfs_create
  #7 vfs_create
  #8 do_mknodat
  #9 __do_sys_mknod
  #10 __se_sys_mknod
  #11 __x64_sys_mknod
  #12 do_syscall_x64
  #13 do_syscall_64
  ... 2 more

### Tasks worth a look
`repro` (pid 395), crashed here:
  #0 iowrite8
  #1 pvpanic_send_event
  #2 pvpanic_panic_notify
  #3 notifier_call_chain
  #4 atomic_notifier_call_chain
  #5 panic
  #6 check_panic_on_warn
  #7 check_panic_on_warn
  #8 __warn
  #9 __report_bug
  #10 report_bug
  #11 handle_bug
  #12 exc_invalid_op
  #13 asm_exc_invalid_op
  ... 16 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
