## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: KASAN: panic_on_warn set ...

Kernel log: `BUG: KASAN: slab-use-after-free in release_card_device+0x135/0x160`
Panicking task: `repro` (pid 373)

### Most likely cause
- **Memory error caught by KASAN (slab-use-after-free):** Read of 1 bytes at ffff88800f2685d1 in `release_card_device`, on the path `release_card_device` (init.c:604), `device_release` (core.c:2636), `kobject_put` (kobject.c:689), `snd_card_file_remove` (init.c:1125). The address is in a 8192-byte object of slab cache `kmalloc-8k` at ffff88800f268000, 1489 bytes inside of the freed 8192-byte region. The object was used after it was freed. Freed by task 372: `release_nodes` (devres.c:50), `devres_release_all` (devres.c:576), `device_unbind_cleanup` (dd.c:597), `device_release_driver_internal` (dd.c:1354). Allocated by task 371: `__devres_alloc_node` (devres.c:141), `snd_devm_card_new` (init.c:235), `loopback_probe` [snd_aloop], `platform_probe` (platform.c:1439). The free and the use ran in different tasks: a lifetime race. Something still referenced the object when it was freed (a timer, work item, RCU reader, socket or file still in use). Fix the lifetime at the free site or at the owner that should hold a reference (stop, cancel or flush the users before freeing; take a reference; clear the pointer under the lock), not by adding a check at the use.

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
  #13 snd_card_do_free
  ... 17 more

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
  #11 end_report
  #12 kasan_report
  #13 snd_card_do_free
  ... 17 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
