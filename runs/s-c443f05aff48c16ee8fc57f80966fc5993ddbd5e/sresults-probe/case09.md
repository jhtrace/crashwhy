## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: Fatal exception

Kernel log: `kernel BUG at fs/ocfs2/alloc.c:5875!`
Panicking task: `repro` (pid 394)

### Most likely cause
- **Assertion failed (BUG_ON/BUG()):** the check in `ocfs2_truncate_log_append` at fs/ocfs2/alloc.c:5875 fired. Values at the check: in `ocfs2_truncate_log_append`: handle->h_total_credits=3, handle->h_revoke_credits=0, handle->h_revoke_credits_requested=0, handle->h_ref=1, handle->h_err=0, start_blk=19200, num_clusters=1, start_cluster=600, tl_bh->b_state=25, tl_bh->b_blocknr=77, tl_bh->b_size=512; in `ocfs2_remove_btree_range`: cpos=3, len=1, refcount_loc=27297, refcount_tree_locked=False, ret=0, credits=0, extra_blocks=0, phys_blkno=19200, meta_ac=NULL, ref_tree=NULL; in `ocfs2_remove_inode_range`: byte_start=49152, done=0, cluster_in_el=7, refcount_loc=27297. Some of these are on-disk fields (little/big-endian types), so they came from the storage image as written: `di->i_generation`=3923141825, `di->i_suballoc_slot`=65535, `di->i_suballoc_bit`=13, `di->i_links_count_hi`=0, `di->i_xattr_inline_size`=0, `di->i_clusters`=0, `tl->tl_count`=2087, `tl->tl_used`=0. A corrupt or crafted image reaches this check with values the code never validated. Validate these fields where the structure is first read from disk and fail with a corruption error there; do not just remove the assertion. Existing validators in that module: `ocfs2_block_check_compute`, `ocfs2_block_check_compute_bhs`, `ocfs2_block_check_validate`, `ocfs2_block_check_validate_bhs`, `ocfs2_block_check_validate_bhs.part.0`, `ocfs2_check_dir_entry.isra.0`, `ocfs2_check_dir_for_entry`, `ocfs2_check_dir_trailer.isra.0`.

Your modules (debug info): ocfs2
Other modules on these stacks (not yours, no debug info): none; 263 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 ocfs2_truncate_log_append [ocfs2] at alloc.c:5875
  #1 ocfs2_remove_btree_range [ocfs2] at alloc.c:5796
  #2 ocfs2_remove_inode_range [ocfs2] at file.c:1906
  #3 ocfs2_reflink_remap_extent [ocfs2] at refcounttree.c:4568
  #4 ocfs2_reflink_remap_blocks [ocfs2] at refcounttree.c:4715
  #5 ocfs2_remap_file_range [ocfs2] at file.c:2739
  #6 vfs_copy_file_range
  #7 __do_sys_copy_file_range
  #8 do_syscall_x64
  #9 do_syscall_64
  #10 entry_SYSCALL_64
  #11 0x41d6cd

### Tasks worth a look
`repro` (pid 394), crashed here:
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
  #13 ocfs2_truncate_log_append [ocfs2] at alloc.c:5875
  ... 11 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
