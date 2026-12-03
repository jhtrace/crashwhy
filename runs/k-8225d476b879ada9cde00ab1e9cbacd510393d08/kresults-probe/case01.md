provided file /home/runner/work/mcp-windbg/mcp-windbg/kcases/case01/fabplug.ko did not match any loaded modules; ignoring
## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: softlockup: hung tasks

Kernel log: `watchdog: BUG: soft lockup - CPU#1 stuck for 8s! [fab_queue:86]`
Panicking task: `fab_queue` (pid 86)

### Most likely cause
- **Spinning on a spin lock:** `fab_queue` (pid 86) on CPU 1 waits for `g_q_lock` in `q_timer_fn` (fabnet.c:547); no task in the dump holds it in our code (`g_q_lock` is used by `enqueue_burst` (fabnet.c:556), `enqueue_burst` (fabnet.c:561), `q_timer_fn` (fabnet.c:547), `q_timer_fn` (fabnet.c:549)).

Your modules (debug info): fabnet, fabplug
Other modules (not yours, no debug info): contosoflt

### Tasks worth a look
`fab_queue` (pid 86), spins on `g_q_lock`:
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
  ... 25 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
