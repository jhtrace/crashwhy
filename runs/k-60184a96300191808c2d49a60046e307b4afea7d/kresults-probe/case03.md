provided file /home/runner/work/mcp-windbg/mcp-windbg/kcases/case03/fabplug.ko did not match any loaded modules; ignoring
## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: hung_task: blocked tasks

Kernel log: `INFO: task kworker/1:2:67 blocked for more than 5 seconds.`
Panicking task: `khungtaskd` (pid 36)

### Most likely cause
- **Deadlock between a lock and a work flush:** `fab_suspend` (pid 87) holds `g_dev_lock` and waits in flush_work() for `g_stats_work` (`stats_work_fn`) to finish, in `suspend_device` (fabnet.c:529). That work is running on `kworker/1:2` (pid 67), which waits for `g_dev_lock` in `stats_work_fn` (fabnet.c:516), so the work can never finish. Do not flush (or cancel_work_sync) a work item while holding a lock its function takes: drop the lock before flushing. (`g_dev_lock` is used by `stats_work_fn` (fabnet.c:516), `stats_work_fn` (fabnet.c:518), `suspend_device` (fabnet.c:525), `suspend_device` (fabnet.c:530))

Your modules (debug info): fabnet, fabplug
Other modules (not yours, no debug info): contosoflt

### Tasks worth a look
`fab_suspend` (pid 87), flushes `g_stats_work` holding `g_dev_lock`:
  #0 context_switch
  #1 __schedule
  #2 __schedule_loop
  #3 schedule
  #4 schedule_timeout
  #5 do_wait_for_common
  #6 __wait_for_common
  #7 __flush_work
  #8 suspend_device [fabnet] at fabnet.c:529
  #9 suspend_thread [fabnet] at fabnet.c:535
  #10 kthread
  #11 ret_from_fork
  #12 ret_from_fork_asm
`kworker/1:2` (pid 67), waits for `g_dev_lock`:
  #0 context_switch
  #1 __schedule
  #2 __schedule_loop
  #3 schedule
  #4 schedule_preempt_disabled
  #5 __mutex_lock_common
  #6 __mutex_lock
  #7 stats_work_fn [fabnet] at fabnet.c:516
  #8 process_one_work
  #9 process_scheduled_works
  #10 worker_thread
  #11 kthread
  #12 ret_from_fork
  #13 ret_from_fork_asm

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
