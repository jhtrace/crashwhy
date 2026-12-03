provided file /home/runner/work/mcp-windbg/mcp-windbg/kcases/case02/fabplug.ko did not match any loaded modules; ignoring
## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: softlockup: hung tasks

Kernel log: `watchdog: BUG: soft lockup - CPU#1 stuck for 8s! [fab_queue:87]`
Panicking task: `fab_queue` (pid 87)

### Most likely cause
- **Spin lock taken again on the same CPU by a timer callback (softirq):** `fab_queue` (pid 87) on CPU 1 holds `g_q_lock` in `enqueue_burst` (fabnet.c:559); a timer callback (softirq) ran on top of it on that CPU, and `q_timer_fn` (fabnet.c:547) spins on the same lock. It can never get it: the holder cannot run until the handler returns. Take `g_q_lock` with spin_lock_bh() (softirq) or spin_lock_irqsave() (hard interrupt) in `enqueue_burst`, so the handler cannot run while it is held (`g_q_lock` is used by `enqueue_burst` (fabnet.c:556), `enqueue_burst` (fabnet.c:561), `q_timer_fn` (fabnet.c:547), `q_timer_fn` (fabnet.c:549)).

Your modules (debug info): fabnet, fabplug
Other modules (not yours, no debug info): contosoflt

### Tasks worth a look
`fab_queue` (pid 87), spins on `g_q_lock` it already holds:
  #0 iowrite8
  #1 pvpanic_send_event
  #2 pvpanic_panic_notify
  #3 notifier_call_chain
  #4 atomic_notifier_call_chain
  #5 panic
  #6 watchdog_timer_fn
  #7 __run_hrtimer
  #8 __hrtimer_run_queues
  #9 hrtimer_interrupt
  #10 local_apic_timer_interrupt
  #11 __sysvec_apic_timer_interrupt
  #12 instr_sysvec_apic_timer_interrupt
  #13 sysvec_apic_timer_interrupt
  ... 24 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
