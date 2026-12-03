## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: KASAN: panic_on_warn set ...

Kernel log: `BUG: KASAN: slab-use-after-free in trace_event_raw_event_hugetlbfs__inode+0x3e6/0x440`
Panicking task: `ksoftirqd/3` (pid 33)

### Most likely cause
- **Memory error caught by KASAN (slab-use-after-free):** Read of 4 bytes at ffff888012096010 in `trace_event_raw_event_hugetlbfs__inode`, on the path `trace_event_raw_event_hugetlbfs__inode` (hugetlbfs.h:36), `hugetlbfs_free_inode` (inode.c:1183). The address is in a 2048-byte object of slab cache `kmalloc-2k` at ffff888012096000, 16 bytes inside of the freed 2048-byte region. The object was used after it was freed. Freed by task 11: `process_one_work` (workqueue.c:3322), `worker_thread` (workqueue.c:3405). Allocated by task 374: `sget_fc` (super.c:320), `get_tree_nodev` (super.c:1268), `vfs_get_tree` (super.c:1700), `fc_mount` (namespace.c:1198). Last related work/RCU queued at: `__queue_work` (workqueue.c:2226), `queue_work_on` (workqueue.c:2452). The free and the use ran in different tasks: a lifetime race. Something still referenced the object when it was freed (a timer, work item, RCU reader, socket or file still in use). Fix the lifetime at the free site or at the owner that should hold a reference (stop, cancel or flush the users before freeing; take a reference; clear the pointer under the lock), not by adding a check at the use.

Your modules (debug info): none found next to the dump
Other modules on these stacks (not yours, no debug info): none; 240 more loaded

### Stack of the crashing task (from the faulting instruction)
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
  #11 end_report
  #12 kasan_report
  #13 do_trace_event_raw_event_hugetlbfs__inode
  ... 13 more

### Tasks worth a look
`ksoftirqd/3` (pid 33), crashed here:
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
  #11 end_report
  #12 kasan_report
  #13 do_trace_event_raw_event_hugetlbfs__inode
  ... 13 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
