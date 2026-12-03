## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: KASAN: panic_on_warn set ...

Kernel log: `BUG: KASAN: null-ptr-deref in l2cap_chan_hold_unless_zero+0x70/0x150 [bluetooth]`
Panicking task: `repro` (pid 2609)

### Most likely cause
- Nothing conclusive was found automatically. Read the stacks below and the kernel log (`dmesg` in the debugger).

Your modules (debug info): bluetooth
Other modules on these stacks (not yours, no debug info): none; 239 more loaded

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
  ... 22 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
