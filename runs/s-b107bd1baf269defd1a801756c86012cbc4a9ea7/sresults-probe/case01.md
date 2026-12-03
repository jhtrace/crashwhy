## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: KASAN: panic_on_warn set ...

Kernel log: `BUG: KASAN: use-after-free in ext4_read_inline_data+0x1e6/0x2a0`
Panicking task: `repro` (pid 379)

### Most likely cause
- **Memory error caught by KASAN (use-after-free):** Read of 68 bytes at ffff88805e96a51a in `ext4_read_inline_data`, on the path `ext4_read_inline_data` (inline.c:214), `ext4_read_inline_dir` (inline.c:1413), `ext4_readdir` (dir.c:163), `iterate_dir` (readdir.c:110). The object was used after it was freed.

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
  #13 check_region_inline
  ... 14 more

### Tasks worth a look
`repro` (pid 379), crashed here:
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
  #13 check_region_inline
  ... 14 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
