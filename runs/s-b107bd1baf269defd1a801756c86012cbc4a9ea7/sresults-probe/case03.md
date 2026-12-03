## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: net/core/rtnetlink.c:4538 at rtmsg_ifinfo_build_skb+0x1de/0x210, CPU#2: repro/373`
Panicking task: `repro` (pid 373)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `rtmsg_ifinfo_build_skb` at net/core/rtnetlink.c:4538 fired, reached from your `macsec_newlink` (macsec.c:4221) and panicked the machine (panic_on_warn). Values at the check: in `rtmsg_ifinfo_build_skb`: type=16, change=0, event=2, new_nsid=NULL, new_ifindex=0, portid=0, nlh=NULL, err=-90; in `rtmsg_ifinfo_event`: nlh=NULL, portid=0, new_ifindex=0, new_nsid=NULL, flags=3264, event=2, change=0, type=16; in `rtmsg_ifinfo_event`: nlh=NULL, portid=0, new_ifindex=0, new_nsid=NULL, flags=3264, event=2, change=0, type=16; in `notifier_call_chain`: val=12, nr_to_call=-1, nr_calls=NULL, ret=0.

Your modules (debug info): macsec
Other modules on these stacks (not yours, no debug info): none; 239 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 rtmsg_ifinfo_build_skb
  #1 rtmsg_ifinfo_event
  #2 rtmsg_ifinfo_event
  #3 rtnetlink_event
  #4 notifier_call_chain
  #5 call_netdevice_notifiers_extack
  #6 call_netdevice_notifiers
  #7 netdev_features_change
  #8 netdev_update_features
  #9 netdev_update_features
  #10 netif_disable_lro
  #11 inetdev_init
  #12 inetdev_event
  #13 notifier_call_chain
  ... 22 more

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
  ... 39 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
