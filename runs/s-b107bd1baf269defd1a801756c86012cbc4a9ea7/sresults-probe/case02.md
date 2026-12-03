## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: KASAN: panic_on_warn set ...

Kernel log: `BUG: KASAN: null-ptr-deref in netlink_has_listeners+0x21/0x170`
Panicking task: `repro` (pid 372)

### Most likely cause
- Nothing conclusive was found automatically. Read the stacks below and the kernel log (`dmesg` in the debugger).

Your modules (debug info): none found next to the dump
Other modules on these stacks (not yours, no debug info): netdevsim; 239 more loaded

### Stack of the crashing task (from the faulting instruction)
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
  #11 end_report
  #12 kasan_report
  #13 check_region_inline
  ... 34 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
