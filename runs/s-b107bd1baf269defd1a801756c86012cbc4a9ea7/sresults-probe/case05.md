## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: kernel/trace/ring_buffer.c:7875 at ring_buffer_map_get_reader+0x469/0x8c0, CPU#1: repro/375`
Panicking task: `repro` (pid 375)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `ring_buffer_map_get_reader` at kernel/trace/ring_buffer.c:7875 fired and panicked the machine (panic_on_warn). Values at the check: in `ring_buffer_map_get_reader`: reader=NULL, flags=582; in `vfs_ioctl`: arg=0, error=-25.

Your modules (debug info): none found next to the dump
Other modules on these stacks (not yours, no debug info): none; 240 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 ring_buffer_map_get_reader
  #1 tracing_buffers_ioctl
  #2 vfs_ioctl
  #3 __do_sys_ioctl
  #4 __se_sys_ioctl
  #5 __x64_sys_ioctl
  #6 do_syscall_x64
  #7 do_syscall_64
  #8 entry_SYSCALL_64
  #9 0x41e21d

### Tasks worth a look
`repro` (pid 375), crashed here:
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
  ... 13 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
