## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: CPU: 0 PID: 397 at fs/nilfs2/btree.c:2319 nilfs_btree_assign+0x2aa/0x370 [nilfs2]`
Panicking task: `segctord` (pid 397)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `nilfs_btree_assign` at fs/nilfs2/btree.c:2319 fired and panicked the machine (panic_on_warn). Values at the check: in `nilfs_btree_assign`: blocknr=56, path->bp_index=0, ret=-2; in `nilfs_bmap_assign`: blocknr=56; in `nilfs_segctor_update_payload_blocknr`: blocknr=56, nfinfo=2, ndatablk=0.

Your modules (debug info): nilfs2
Other modules on these stacks (not yours, no debug info): none; 263 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 nilfs_btree_assign [nilfs2] at btree.c:2319
  #1 nilfs_bmap_assign [nilfs2] at bmap.c:390
  #2 nilfs_segctor_update_payload_blocknr [nilfs2] at segment.c:1628
  #3 nilfs_segctor_assign [nilfs2] at segment.c:1628
  #4 nilfs_segctor_do_construct [nilfs2] at segment.c:1628
  #5 nilfs_segctor_construct [nilfs2] at segment.c:2455
  #6 nilfs_segctor_thread_construct [nilfs2] at segment.c:2589
  #7 nilfs_segctor_thread [nilfs2] at segment.c:2589
  #8 kthread
  #9 ret_from_fork
  #10 ret_from_fork_asm

### Tasks worth a look
`segctord` (pid 397), crashed here:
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
  ... 11 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
