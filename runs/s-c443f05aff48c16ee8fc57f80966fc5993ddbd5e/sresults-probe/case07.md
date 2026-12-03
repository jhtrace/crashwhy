## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: Fatal exception

Kernel log: `kernel BUG at fs/ocfs2/buffer_head_io.c:45!`
Panicking task: `repro` (pid 396)

### Most likely cause
- **Assertion failed (BUG_ON/BUG()):** the check in `ocfs2_write_block` at fs/ocfs2/buffer_head_io.c:45 fired. Values at the check: in `ocfs2_write_block`: bh->b_state=25, bh->b_blocknr=0, bh->b_size=512, ci->ci_created_trans=0, ci->ci_last_trans=0, ci->ci_flags=2, ci->ci_num_cached=2, ret=0.

Your modules (debug info): ocfs2
Other modules on these stacks (not yours, no debug info): none; 263 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 ocfs2_write_block [ocfs2] at buffer_head_io.c:45
  #1 ocfs2_update_disk_slot [ocfs2] at slot_map.c:197
  #2 ocfs2_find_slot [ocfs2] at slot_map.c:482
  #3 ocfs2_mount_volume [ocfs2] at super.c:1805
  #4 ocfs2_fill_super [ocfs2] at super.c:1805
  #5 mount_bdev
  #6 legacy_get_tree
  #7 vfs_get_tree
  #8 do_new_mount
  #9 path_mount
  #10 do_mount
  #11 __do_sys_mount
  #12 __se_sys_mount
  #13 __x64_sys_mount
  ... 4 more

### Tasks worth a look
`repro` (pid 396), crashed here:
  #0 iowrite8
  #1 pvpanic_send_event
  #2 pvpanic_panic_notify
  #3 notifier_call_chain
  #4 atomic_notifier_call_chain
  #5 panic
  #6 oops_end
  #7 do_trap_no_signal
  #8 do_trap
  #9 do_error_trap
  #10 handle_invalid_op
  #11 exc_invalid_op
  #12 asm_exc_invalid_op
  #13 ocfs2_write_block [ocfs2] at buffer_head_io.c:45
  ... 17 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
