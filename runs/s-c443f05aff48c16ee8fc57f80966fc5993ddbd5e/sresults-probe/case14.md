## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: CPU: 3 PID: 395 at fs/inode.c:331 drop_nlink+0x25/0x40`
Panicking task: `repro` (pid 395)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `drop_nlink` at fs/inode.c:331 fired, reached from your `f2fs_i_links_write` (dir.c:891) and panicked the machine (panic_on_warn). Values at the check: in `f2fs_i_links_write`: inc=False. The inode is 4, a directory, with i_nlink=0: its link count was already 0 when the code changed it, so it was wrong before this call (a directory needs at least 2). If it was read from disk that way, the on-disk link count was never checked when the inode was loaded. Some of these are on-disk fields (little/big-endian types), so they came from the storage image as written: `de->hash_code`=3977478474, `de->ino`=4, `de->name_len`=5. A corrupt or crafted image reaches this check with values the code never validated. Validate these fields where the structure is first read from disk and fail with a corruption error there; do not just remove the assertion. Existing validators in that module: `f2fs_check_nid_range`, `f2fs_check_write_pointer`, `f2fs_inode_chksum_verify`, `f2fs_sanity_check_ckpt`, `f2fs_sanity_check_inline_data`, `sanity_check_extent_cache`, `validate_checkpoint.constprop.0`.

Your modules (debug info): f2fs
Other modules on these stacks (not yours, no debug info): none; 263 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 drop_nlink
  #1 f2fs_i_links_write [f2fs] at dir.c:891
  #2 f2fs_drop_nlink [f2fs] at dir.c:891
  #3 f2fs_unlink [f2fs] at namei.c:583
  #4 vfs_rmdir
  #5 vfs_rmdir
  #6 do_rmdir
  #7 __do_sys_rmdir
  #8 __se_sys_rmdir
  #9 __x64_sys_rmdir
  #10 do_syscall_x64
  #11 do_syscall_64
  #12 entry_SYSCALL_64
  #13 0x41ea8b
  ... 1 more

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
  ... 15 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
