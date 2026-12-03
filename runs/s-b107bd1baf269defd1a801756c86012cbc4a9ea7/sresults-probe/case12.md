## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: fs/buffer.c:1093 at mark_buffer_dirty+0x1ff/0x270, CPU#1: repro/373`
Panicking task: `repro` (pid 373)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `mark_buffer_dirty` at fs/buffer.c:1093 fired, reached from your `minix_new_inode` (bitmap.c:246) and panicked the machine (panic_on_warn). Values at the check: in `mark_buffer_dirty`: bh->b_state=1049, bh->b_blocknr=2, bh->b_size=1024; in `minix_new_inode`: mode=16832, i=0.

Your modules (debug info): minix
Other modules on these stacks (not yours, no debug info): none; 239 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 mark_buffer_dirty
  #1 minix_new_inode [minix] at bitmap.c:246
  #2 minix_mkdir [minix] at namei.c:113
  #3 vfs_mkdir
  #4 filename_mkdirat
  #5 __do_sys_mkdir
  #6 __se_sys_mkdir
  #7 __x64_sys_mkdir
  #8 do_syscall_x64
  #9 do_syscall_64
  #10 entry_SYSCALL_64
  #11 0x41fd7b

### Tasks worth a look
`repro` (pid 373), crashed here:
  #0 __outb
  #1 iowrite8
  #2 pvpanic_send_event
  #3 pvpanic_send_event
  #4 pvpanic_panic_notify
  #5 notifier_call_chain
  #6 atomic_notifier_call_chain
  #7 vpanic
  #8 panic
  #9 check_panic_on_warn
  #10 check_panic_on_warn
  #11 __warn
  #12 __report_bug
  #13 report_bug
  ... 15 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
