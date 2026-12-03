## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: mm/page_alloc.c:5280 at __alloc_frozen_pages_noprof+0xc56/0x2ad0, CPU#2: repro/374`
Panicking task: `repro` (pid 374)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `__alloc_frozen_pages_noprof` at mm/page_alloc.c:5280 fired, reached from your `_kmalloc_noprof` (rgrp.c:766) and panicked the machine (panic_on_warn). Values at the check: in `__alloc_frozen_pages_noprof`: gfp=265536, order=11, preferred_nid=0, nodemask=NULL, alloc_flags=1; in `alloc_pages_mpol`: gfp=265536, order=11; in `___kmalloc_large_node`: size=5242880, flags=265536, ptr=NULL, order=11; in `__kmalloc_large_node_noprof`: size=5242880, flags=3392, node=-1; in `__do_kmalloc_node`: node=-1, flags=3392, b=NULL, size=5242880.

Your modules (debug info): gfs2
Other modules on these stacks (not yours, no debug info): none; 239 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 __alloc_frozen_pages_noprof
  #1 alloc_pages_mpol
  #2 ___kmalloc_large_node
  #3 __kmalloc_large_node_noprof
  #4 __do_kmalloc_node
  #5 __kmalloc_noprof
  #6 _kmalloc_noprof [gfs2] at rgrp.c:766
  #7 _kzalloc_noprof [gfs2] at rgrp.c:766
  #8 compute_bitstructs [gfs2] at rgrp.c:766
  #9 read_rindex_entry [gfs2] at rgrp.c:766
  #10 gfs2_ri_update [gfs2] at rgrp.c:1001
  #11 gfs2_rindex_update [gfs2] at rgrp.c:1051
  #12 init_inodes [gfs2] at ops_fstype.c:872
  #13 gfs2_fill_super [gfs2] at ops_fstype.c:1250
  ... 15 more

### Tasks worth a look
`repro` (pid 374), crashed here:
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
  #11 __warn
  #12 __report_bug
  #13 report_bug
  ... 32 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
