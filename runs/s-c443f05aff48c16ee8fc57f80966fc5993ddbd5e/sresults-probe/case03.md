## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: Fatal exception

Kernel log: `kernel BUG at fs/hfs/inode.c:442!`
Panicking task: `kworker/u8:2` (pid 57)

### Most likely cause
- **Assertion failed (BUG_ON/BUG()):** the check in `hfs_write_inode` at fs/hfs/inode.c:442 fired. Values at the check: in `hfs_write_inode`: res=0; in `__writeback_single_inode`: nr_to_write=6144, ret=0.

Your modules (debug info): hfs
Other modules on these stacks (not yours, no debug info): none; 263 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 hfs_write_inode [hfs] at inode.c:442
  #1 write_inode
  #2 __writeback_single_inode
  #3 writeback_sb_inodes
  #4 __writeback_inodes_wb
  #5 wb_writeback
  #6 wb_check_background_flush
  #7 wb_do_writeback
  #8 wb_workfn
  #9 process_one_work
  #10 process_scheduled_works
  #11 worker_thread
  #12 kthread
  #13 ret_from_fork
  ... 1 more

### Tasks worth a look
`kworker/u8:2` (pid 57), crashed here:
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
  #13 hfs_write_inode [hfs] at inode.c:442
  ... 14 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
