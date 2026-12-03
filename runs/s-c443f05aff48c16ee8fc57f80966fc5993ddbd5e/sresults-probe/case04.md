## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: CPU: 2 PID: 11 at net/mac80211/rate.c:380 __rate_control_send_low+0xef/0x150 [mac80211]`
Panicking task: `kworker/u8:0` (pid 11)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `__rate_control_send_low` at net/mac80211/rate.c:380 fired and panicked the machine (panic_on_warn). Values at the check: in `__rate_control_send_low`: info->flags=1208033296, info->band=0, info->status_data_idr=0, info->status_data=0, info->hw_queue=0; in `rate_control_send_low`: use_basicrate=False; in `rate_control_get_rate`: priv_sta=NULL, ista=NULL.

Your modules (debug info): mac80211
Other modules on these stacks (not yours, no debug info): cfg80211; 262 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 __rate_control_send_low [mac80211] at rate.c:380
  #1 rate_control_send_low [mac80211] at rate.c:405
  #2 rate_control_get_rate [mac80211] at rate.c:921
  #3 ieee80211_tx_h_rate_ctrl [mac80211] at tx.c:772
  #4 invoke_tx_handlers_late [mac80211] at tx.c:1851
  #5 ieee80211_tx [mac80211] at tx.c:1974
  #6 __ieee80211_tx_skb_tid_band [mac80211] at tx.c:6210
  #7 ieee80211_tx_skb_tid_band [mac80211] at scan.c:642
  #8 ieee80211_send_scan_probe_req [mac80211] at scan.c:642
  #9 ieee80211_scan_state_send_probe [mac80211] at scan.c:642
  #10 ieee80211_scan_work [mac80211] at scan.c:1126
  #11 0xffffffffc0dde14e [cfg80211]
  #12 process_one_work
  #13 process_scheduled_works
  ... 4 more

### Tasks worth a look
`kworker/u8:0` (pid 11), crashed here:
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
  ... 18 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
