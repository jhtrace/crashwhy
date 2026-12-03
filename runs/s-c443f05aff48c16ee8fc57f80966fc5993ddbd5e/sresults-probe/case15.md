## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: Fatal exception

Kernel log: `kernel BUG at fs/ext4/inline.c:235!`
Panicking task: `repro` (pid 2307)

### Most likely cause
- **Assertion failed (BUG_ON/BUG()):** the check in `ext4_write_inline_data` at fs/ext4/inline.c:235 fired. Values at the check: in `ext4_write_inline_data`: iloc->offset=256, iloc->block_group=0, pos=0, len=120, cp_len=0; in `ext4_write_inline_data_end`: pos=0, len=120, copied=120, handle=NULL, no_expand=0; in `generic_perform_write`: pos=0, written=0, offset=0, bytes=120, copied=120, fsdata=NULL.

Your modules (debug info): none found next to the dump
Other modules on these stacks (not yours, no debug info): none; 264 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 ext4_write_inline_data
  #1 ext4_write_inline_data_end
  #2 generic_perform_write
  #3 ext4_buffered_write_iter
  #4 call_write_iter
  #5 new_sync_write
  #6 vfs_write
  #7 ksys_write
  #8 do_syscall_x64
  #9 do_syscall_64
  #10 entry_SYSCALL_64
  #11 0x42419d
  #12 0xcba144dcd09d22dc

### Tasks worth a look
`repro` (pid 2307), crashed here:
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
  #13 ext4_write_inline_data
  ... 12 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
