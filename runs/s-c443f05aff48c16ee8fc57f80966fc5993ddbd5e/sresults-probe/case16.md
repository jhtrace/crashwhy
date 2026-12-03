## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: CPU: 3 PID: 396 at fs/ext4/xattr.c:1057 ext4_xattr_inode_update_ref+0x1ea/0x230`
Panicking task: `repro` (pid 396)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `ext4_xattr_inode_update_ref` at fs/ext4/xattr.c:1057 fired and panicked the machine (panic_on_warn). Values at the check: in `ext4_xattr_inode_update_ref`: handle->h_total_credits=1425015039, handle->h_revoke_credits=1408237823, handle->h_revoke_credits_requested=1408237823, handle->h_ref=-1510997761, handle->h_err=-2014314242, ref_change=-1, ret=0; in `ext4_xattr_inode_dec_ref_all`: block_csum=False, extra_credits=6, skip_quota=False, dirty=False, credits=8.

Your modules (debug info): none found next to the dump
Other modules on these stacks (not yours, no debug info): none; 264 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 ext4_xattr_inode_update_ref
  #1 ext4_xattr_inode_dec_ref
  #2 ext4_xattr_inode_dec_ref_all
  #3 ext4_xattr_delete_inode
  #4 ext4_evict_inode
  #5 evict
  #6 ext4_orphan_cleanup
  #7 __ext4_fill_super
  #8 ext4_fill_super
  #9 get_tree_bdev
  #10 vfs_get_tree
  #11 do_new_mount
  #12 path_mount
  #13 do_mount
  ... 7 more

### Tasks worth a look
`repro` (pid 396), crashed here:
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
  ... 21 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
