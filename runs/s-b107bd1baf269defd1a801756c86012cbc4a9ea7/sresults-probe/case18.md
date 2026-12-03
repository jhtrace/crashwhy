## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: net/wireless/scan.c:1797 at __cfg80211_bss_update+0x12a8/0x1ce0 [cfg80211], CPU#3: repro/378`
Panicking task: `repro` (pid 378)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `cfg80211_combine_bsses` at net/wireless/scan.c:1797 fired and panicked the machine (panic_on_warn). Values at the check: in `cfg80211_combine_bsses`: n_entries=2; in `__cfg80211_bss_update`: found=NULL; in `cfg80211_inform_single_bss_data`: signal_valid=True, ts=4294670105.

Your modules (debug info): cfg80211
Other modules on these stacks (not yours, no debug info): mac80211; 238 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 cfg80211_combine_bsses [cfg80211] at scan.c:1797
  #1 __cfg80211_bss_update [cfg80211] at scan.c:1797
  #2 cfg80211_inform_single_bss_data [cfg80211] at scan.c:2378
  #3 cfg80211_inform_bss_data [cfg80211] at scan.c:3241
  #4 cfg80211_inform_bss_frame_data [cfg80211] at scan.c:3333
  #5 0xffffffffc2c44c0a [mac80211]
  #6 0xffffffffc2c454ad [mac80211]
  #7 0xffffffffc2cd2aa7 [mac80211]
  #8 0xffffffffc2cd3d15 [mac80211]
  #9 0xffffffffc2cd5053 [mac80211]
  #10 0xffffffffc2c0ab82 [mac80211]
  #11 tasklet_action_common
  #12 handle_softirqs
  #13 do_softirq
  ... 23 more

### Tasks worth a look
`repro` (pid 378), crashed here:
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
  ... 40 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
