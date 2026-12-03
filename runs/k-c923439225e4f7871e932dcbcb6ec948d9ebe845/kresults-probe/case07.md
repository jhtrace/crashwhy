provided file /home/runner/work/mcp-windbg/mcp-windbg/kcases/case07/fabplug.ko did not match any loaded modules; ignoring
## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: softlockup: hung tasks

Kernel log: `watchdog: BUG: soft lockup - CPU#0 stuck for 8s! [fab_routes:87]`
Panicking task: `fab_routes` (pid 87)

### Most likely cause
- **Spin lock deadlock (ABBA):** `fab_routes` (pid 87) on CPU 0 holds `g_route_lock` and spins on `g_stats_lock` in `update_routes` (fabnet.c:179); `fab_stats` (pid 88) on CPU 1 holds `g_stats_lock` and spins on `g_route_lock` in `publish_stats` (fabnet.c:189). The two functions take the same locks in opposite orders, so each CPU waits forever for the lock the other holds and the soft-lockup watchdog fired. Take the locks in one fixed order everywhere (`g_stats_lock` is used by `publish_stats` (fabnet.c:187), `publish_stats` (fabnet.c:192), `update_routes` (fabnet.c:179), `update_routes` (fabnet.c:181); `g_route_lock` is used by `publish_stats` (fabnet.c:189), `publish_stats` (fabnet.c:191), `update_routes` (fabnet.c:176), `update_routes` (fabnet.c:182)).

Your modules (debug info): fabnet, fabplug
Other modules (not yours, no debug info): contosoflt

### Tasks worth a look
`fab_routes` (pid 87), spins on `g_stats_lock`:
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
  ... 10 more
`fab_stats` (pid 88), spins on `g_route_lock`:
  #0 native_halt
  #1 stop_this_cpu
  #2 smp_stop_nmi_callback
  #3 nmi_handle
  #4 nmi_handle
  #5 default_do_nmi
  #6 exc_nmi
  #7 asm_exc_nmi
  #8 panic_smp_self_stop
  #9 panic
  #10 watchdog_timer_fn
  #11 __run_hrtimer
  #12 __hrtimer_run_queues
  #13 hrtimer_interrupt
  ... 14 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
