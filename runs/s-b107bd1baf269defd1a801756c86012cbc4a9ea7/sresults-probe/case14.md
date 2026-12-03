## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: Fatal exception

Kernel log: `Oops: general protection fault, probably for non-canonical address 0xdffffc0000000007: 0000 [#1] SMP KASAN NOPTI`
Panicking task: `repro` (pid 372)

### Most likely cause
- **NULL pointer dereference** at 0x38 in `0xffffffffc2c8d7d1`, not in your modules.

Your modules (debug info): tun
Other modules on these stacks (not yours, no debug info): ieee802154; 238 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 0xffffffffc2c8d7d1 [ieee802154]
  #1 genl_dumpit
  #2 netlink_dump
  #3 __netlink_dump_start
  #4 genl_family_rcv_msg_dumpit
  #5 genl_family_rcv_msg
  #6 genl_rcv_msg
  #7 netlink_rcv_skb
  #8 genl_rcv
  #9 netlink_unicast_kernel
  #10 netlink_unicast
  #11 netlink_sendmsg
  #12 sock_sendmsg_nosec
  #13 __sock_sendmsg
  ... 9 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
