## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: Fatal exception in interrupt

Kernel log: `kernel BUG at net/core/skbuff.c:2305!`
Panicking task: `repro` (pid 371)

### Most likely cause
- **Assertion failed (BUG_ON/BUG()):** the check in `pskb_expand_head` at net/core/skbuff.c:2305 fired, reached from your `tipc_aead_decrypt` (crypto.c:894). Values at the check: in `pskb_expand_head`: nhead=0, gfp_mask=2080, osize=384; in `__pskb_pull_tail`: delta=0; in `skb_cow_data`: tailbits=0; in `tipc_crypto_rcv`: rx=NULL, rc=-126.

Your modules (debug info): tipc
Other modules on these stacks (not yours, no debug info): none; 239 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 pskb_expand_head
  #1 __pskb_pull_tail
  #2 skb_cow_data
  #3 tipc_aead_decrypt [tipc] at crypto.c:894
  #4 tipc_crypto_rcv [tipc] at crypto.c:894
  #5 tipc_rcv [tipc] at node.c:2117
  #6 tipc_l2_rcv_msg [tipc] at bearer.c:669
  #7 deliver_ptype_list_skb
  #8 __netif_receive_skb_core
  #9 __netif_receive_skb_one_core
  #10 process_backlog
  #11 __napi_poll
  #12 napi_poll
  #13 net_rx_action
  ... 32 more

### Tasks worth a look
`repro` (pid 371), crashed here:
  #0 __outb
  #1 iowrite8
  #2 pvpanic_send_event
  #3 pvpanic_send_event
  #4 pvpanic_panic_notify
  #5 notifier_call_chain
  #6 atomic_notifier_call_chain
  #7 vpanic
  #8 panic
  #9 oops_end
  #10 do_trap_no_signal
  #11 do_trap
  #12 do_error_trap
  #13 handle_invalid_op
  ... 48 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
