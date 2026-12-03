## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: net/mac80211/offchannel.c:402 at ieee80211_start_next_roc+0x10e/0x1c0 [mac80211], CPU#3: kworker/u16:0/12`
Panicking task: `kworker/u16:0` (pid 12)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `ieee80211_start_next_roc` at net/mac80211/offchannel.c:402 fired and panicked the machine (panic_on_warn). Values at the check: in `ieee80211_start_next_roc`: roc->start_time=4294672640, roc->duration=2587, roc->req_duration=2587, roc->cookie=0, roc->mgmt_tx_cookie=4294967295.

Your modules (debug info): mac80211
Other modules on these stacks (not yours, no debug info): cfg80211; 238 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 ieee80211_start_next_roc [mac80211] at offchannel.c:402
  #1 ieee80211_scan_work [mac80211] at scan.c:1193
  #2 0xffffffffc24008c9 [cfg80211]
  #3 process_one_work
  #4 process_scheduled_works
  #5 worker_thread
  #6 kthread
  #7 ret_from_fork
  #8 ret_from_fork_asm

### Tasks worth a look
`kworker/u16:0` (pid 12), crashed here:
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
  ... 12 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
