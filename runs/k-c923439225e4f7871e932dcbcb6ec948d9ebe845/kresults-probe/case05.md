provided file /home/runner/work/mcp-windbg/mcp-windbg/kcases/case05/fabplug.ko did not match any loaded modules; ignoring
## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: hung_task: blocked tasks

Kernel log: `INFO: task fab_reader/2:88 blocked for more than 5 seconds.`
Panicking task: `khungtaskd` (pid 36)

### Most likely cause
- **Mutex deadlock:** `fab_reload` (pid 84) holds `g_cfg_lock` and waits for `g_peer_lock` in `reload_config` (fabnet.c:218); `fab_peer` (pid 85) holds `g_peer_lock` and waits for `g_cfg_lock` in `add_peer` (fabnet.c:229). The locks are taken in opposite orders: take them in one fixed order everywhere (`g_cfg_lock` is used by `add_peer` (fabnet.c:229), `add_peer` (fabnet.c:231), `reload_config` (fabnet.c:215), `reload_config` (fabnet.c:221); `g_peer_lock` is used by `add_peer` (fabnet.c:226), `add_peer` (fabnet.c:232), `read_peers` (fabnet.c:237), `read_peers` (fabnet.c:239), `reload_config` (fabnet.c:218), `reload_config` (fabnet.c:220)). 3 more task(s) wait behind them (`g_peer_lock`).

Your modules (debug info): fabnet, fabplug
Other modules (not yours, no debug info): contosoflt

### Tasks worth a look
`fab_reload` (pid 84), waits for `g_peer_lock`:
  #0 context_switch
  #1 __schedule
  #2 __schedule_loop
  #3 schedule
  #4 schedule_preempt_disabled
  #5 __mutex_lock_common
  #6 __mutex_lock
  #7 reload_config [fabnet] at fabnet.c:218
  #8 reload_thread [fabnet] at fabnet.c:244
  #9 kthread
  #10 ret_from_fork
  #11 ret_from_fork_asm
`fab_peer` (pid 85), waits for `g_cfg_lock`:
  #0 context_switch
  #1 __schedule
  #2 __schedule_loop
  #3 schedule
  #4 schedule_preempt_disabled
  #5 __mutex_lock_common
  #6 __mutex_lock
  #7 add_peer [fabnet] at fabnet.c:229
  #8 peer_thread [fabnet] at fabnet.c:250
  #9 kthread
  #10 ret_from_fork
  #11 ret_from_fork_asm

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
