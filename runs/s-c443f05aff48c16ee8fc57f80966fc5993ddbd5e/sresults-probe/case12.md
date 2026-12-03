## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: Fatal exception

Kernel log: `BUG: kernel NULL pointer dereference, address: 0000000000000000`
Panicking task: `repro` (pid 397)

### Most likely cause
- **NULL pointer:** reading 0x0 in `qdsb_get.part.0` (quota.c:357) (inside `_find_first_zero_bit`, called from there). The NULL pointer is `sdp->sd_quota_bitmap` (`struct gfs2_sbd`), which is NULL now. Your code that stores to a field at that offset (likely `sd_quota_bitmap`): `gfs2_quota_cleanup`, `gfs2_quota_init`. Find which of them should have set it for this object and why it did not run, or why the reader runs for an object that never gets it.

Your modules (debug info): gfs2
Other modules on these stacks (not yours, no debug info): none; 263 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 _find_first_zero_bit
  #1 find_first_zero_bit [gfs2] at quota.c:357
  #2 slot_get [gfs2] at quota.c:357
  #3 qdsb_get [gfs2] at quota.c:357
  #4 qdsb_get [gfs2] at quota.c:664
  #5 gfs2_quota_hold [gfs2] at quota.c:664
  #6 gfs2_dinode_dealloc [gfs2] at inode.c:490
  #7 evict_unlinked_inode [gfs2] at super.c:1343
  #8 gfs2_evict_inode [gfs2] at super.c:1343
  #9 evict
  #10 gfs2_put_super [gfs2] at super.c:629
  #11 generic_shutdown_super
  #12 kill_block_super
  #13 deactivate_locked_super
  ... 13 more

### Tasks worth a look
`repro` (pid 397), crashed here:
  #0 iowrite8
  #1 pvpanic_send_event
  #2 pvpanic_panic_notify
  #3 notifier_call_chain
  #4 atomic_notifier_call_chain
  #5 panic
  #6 oops_end
  #7 page_fault_oops
  #8 handle_page_fault
  #9 exc_page_fault
  #10 asm_exc_page_fault
  #11 _find_first_zero_bit
  #12 find_first_zero_bit [gfs2] at quota.c:357
  #13 slot_get [gfs2] at quota.c:357
  ... 24 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
