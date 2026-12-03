## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: net/mac80211/tdls.c:615 at ieee80211_tdls_build_mgmt_packet_data+0x3153/0x3cb0 [mac80211], CPU#0: repro/381`
Panicking task: `repro` (pid 381)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `ieee80211_tdls_add_setup_cfm_ies` at net/mac80211/tdls.c:615 fired and panicked the machine (panic_on_warn). Values at the check: in `ieee80211_tdls_add_setup_cfm_ies`: initiator=True, offset=0, sta=NULL, sband->band=0, sband->n_channels=14, sband->n_bitrates=12, sband->n_iftype_data=2; in `ieee80211_tdls_add_ies`: initiator=True, action_code=2; in `ieee80211_tdls_build_mgmt_packet_data`: ret=0.

Your modules (debug info): mac80211
Other modules on these stacks (not yours, no debug info): cfg80211; 238 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 ieee80211_tdls_add_setup_cfm_ies [mac80211] at tdls.c:615
  #1 ieee80211_tdls_add_ies [mac80211] at tdls.c:615
  #2 ieee80211_tdls_build_mgmt_packet_data [mac80211] at tdls.c:615
  #3 ieee80211_tdls_prep_mgmt_packet [mac80211] at tdls.c:1057
  #4 0xffffffffc247b57e [cfg80211]
  #5 genl_family_rcv_msg_doit
  #6 genl_family_rcv_msg
  #7 genl_rcv_msg
  #8 netlink_rcv_skb
  #9 genl_rcv
  #10 netlink_unicast_kernel
  #11 netlink_unicast
  #12 netlink_sendmsg
  #13 sock_sendmsg_nosec
  ... 11 more

### Tasks worth a look
`repro` (pid 381), crashed here:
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
  ... 28 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
