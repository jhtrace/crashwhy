## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: Fatal exception

Kernel log: `kernel BUG at fs/ocfs2/alloc.c:5826!`
Panicking task: `repro` (pid 397)

### Most likely cause
- **Assertion failed (BUG_ON/BUG()):** the check in `ocfs2_truncate_log_needs_flush` at fs/ocfs2/alloc.c:5826 fired. Values at the check: in `ocfs2_remove_btree_range`: cpos=0, len=1, refcount_loc=0, refcount_tree_locked=True, credits=0, extra_blocks=0, phys_blkno=9552, meta_ac=NULL, ref_tree=NULL; in `ocfs2_commit_truncate`: new_highest_cpos=0, refcount_loc=0, ref_tree=NULL. Some of these are on-disk fields (little/big-endian types), so they came from the storage image as written: `di->i_generation`=3923141825, `di->i_suballoc_slot`=65535, `di->i_suballoc_bit`=13, `di->i_links_count_hi`=0, `di->i_xattr_inline_size`=0, `di->i_clusters`=0, `tl->tl_count`=39, `tl->tl_used`=129. A corrupt or crafted image reaches this check with values the code never validated. Validate these fields where the structure is first read from disk and fail with a corruption error there; do not just remove the assertion. Existing validators in that module: `ocfs2_block_check_compute`, `ocfs2_block_check_compute_bhs`, `ocfs2_block_check_validate`, `ocfs2_block_check_validate_bhs`, `ocfs2_block_check_validate_bhs.part.0`, `ocfs2_check_dir_entry.isra.0`, `ocfs2_check_dir_for_entry`, `ocfs2_check_dir_trailer.isra.0`.

Your modules (debug info): ocfs2
Other modules on these stacks (not yours, no debug info): none; 263 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 ocfs2_truncate_log_needs_flush [ocfs2] at alloc.c:5826
  #1 ocfs2_remove_btree_range [ocfs2] at alloc.c:5751
  #2 ocfs2_commit_truncate [ocfs2] at alloc.c:7360
  #3 ocfs2_truncate_file [ocfs2] at file.c:509
  #4 ocfs2_setattr [ocfs2] at file.c:1211
  #5 notify_change
  #6 do_truncate
  #7 handle_truncate
  #8 do_open
  #9 path_openat
  #10 do_filp_open
  #11 do_sys_openat2
  #12 do_sys_open
  #13 __do_sys_openat
  ... 6 more

### Tasks worth a look
`repro` (pid 397), crashed here:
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
  #13 ocfs2_truncate_log_needs_flush [ocfs2] at alloc.c:5826
  ... 19 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
