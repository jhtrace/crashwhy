## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: Fatal exception

Kernel log: `kernel BUG at fs/gfs2/super.c:76!`
Panicking task: `repro` (pid 395)

### Most likely cause
- **Assertion failed (BUG_ON/BUG()):** the check in `gfs2_jindex_free` at fs/gfs2/super.c:76 fired.

Your modules (debug info): gfs2
Other modules on these stacks (not yours, no debug info): none; 263 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 gfs2_jindex_free [gfs2] at super.c:76
  #1 gfs2_put_super [gfs2] at super.c:650
  #2 generic_shutdown_super
  #3 kill_block_super
  #4 deactivate_locked_super
  #5 cleanup_mnt
  #6 task_work_run
  #7 resume_user_mode_work
  #8 exit_to_user_mode_loop
  #9 exit_to_user_mode_prepare
  #10 __syscall_exit_to_user_mode_work
  #11 syscall_exit_to_user_mode
  #12 do_syscall_64
  #13 entry_SYSCALL_64
  ... 4 more

### Tasks worth a look
`repro` (pid 395), crashed here:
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
  #13 gfs2_jindex_free [gfs2] at super.c:76
  ... 17 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
