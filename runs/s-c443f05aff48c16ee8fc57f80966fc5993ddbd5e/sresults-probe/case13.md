## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: CPU: 3 PID: 408 at kernel/workqueue.c:1755 __queue_work+0x375/0x4c0`
Panicking task: `repro` (pid 408)

### Most likely cause
- **Work queued on a workqueue during teardown:** `queue_delayed_work` (hci_conn.c:1749) queued work while `repro` (pid 400) is tearing the device down in `hci_dev_close_sync` (hci_sync.c:5385). The workqueue is `hci0`. Queuing onto a workqueue that is draining or being destroyed is what this warning catches: a timer of a delayed work or another thread queued it after teardown began. Fix the teardown side: disable or cancel every work item that can still be queued (disable_delayed_work_sync / cancel_delayed_work_sync) before drain_workqueue/destroy_workqueue, under the lock the queuers take.

Your modules (debug info): bluetooth
Other modules on these stacks (not yours, no debug info): none; 263 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 __queue_work
  #1 queue_delayed_work_on
  #2 queue_delayed_work [bluetooth] at hci_conn.c:1749
  #3 hci_conn_drop [bluetooth] at hci_conn.c:1749
  #4 hci_conn_drop [bluetooth] at hci_conn.c:1749
  #5 hci_connect_sco [bluetooth] at hci_conn.c:1749
  #6 sco_connect [bluetooth] at sco.c:279
  #7 sco_sock_connect [bluetooth] at sco.c:279
  #8 __sys_connect
  #9 __do_sys_connect
  #10 __se_sys_connect
  #11 __x64_sys_connect
  #12 do_syscall_x64
  #13 do_syscall_64
  ... 2 more

### Tasks worth a look
`repro` (pid 408), queued the work:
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
  ... 16 more
`repro` (pid 400), tears the device down:
  #0 context_switch
  #1 __schedule
  #2 __schedule_loop
  #3 schedule
  #4 schedule_preempt_disabled
  #5 __mutex_lock_common
  #6 __mutex_lock
  #7 hci_dev_close_sync [bluetooth] at hci_sync.c:5385
  #8 hci_dev_do_close [bluetooth] at hci_core.c:523
  #9 hci_dev_close [bluetooth] at hci_core.c:523
  #10 sock_do_ioctl
  #11 sock_ioctl
  #12 vfs_ioctl
  #13 __do_sys_ioctl
  ... 6 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
