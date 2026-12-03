## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: CPU: 2 PID: 38 at net/mac80211/mlme.c:3235 ieee80211_mgd_probe_ap_send+0x13e/0x150 [mac80211]`
Panicking task: `kworker/u8:1` (pid 38)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `ieee80211_mgd_probe_ap_send` at net/mac80211/mlme.c:3235 fired and panicked the machine (panic_on_warn). Values at the check: in `ieee80211_mgd_probe_ap_send`: sta=NULL; in `process_one_work`: lockdep_start_depth=0.

Your modules (debug info): mac80211
Other modules on these stacks (not yours, no debug info): cfg80211; 262 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 ieee80211_mgd_probe_ap_send [mac80211] at mlme.c:3235
  #1 0xffffffffc0f2014e [cfg80211]
  #2 process_one_work
  #3 process_scheduled_works
  #4 worker_thread
  #5 kthread
  #6 ret_from_fork
  #7 ret_from_fork_asm

### Tasks worth a look
`kworker/u8:1` (pid 38), crashed here:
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
  ... 8 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
