## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: fs/ntfs3/attrib.c:1236 at attr_data_get_block_locked+0x1989/0x1b20 [ntfs3], CPU#1: repro/372`
Panicking task: `repro` (pid 372)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `attr_data_get_block_locked` at fs/ntfs3/attrib.c:1236 fired and panicked the machine (panic_on_warn). Values at the check: in `attr_data_get_block_locked`: run->count=2, run->allocated=64, run_da->count=0, run_da->allocated=0, cluster_bits=16, evcn1=16, total_size=393216, total_size0=0, step=1; in `attr_data_get_block`: vcn=8, clen=1, zero=True, res=NULL, no_da=False; in `ntfs_fallocate`: vcn=8, cend=9. Some of these are on-disk fields (little/big-endian types), so they came from the storage image as written: `ni->std_security_id`=258, `sbi->volume.flags`=1, `sbi->security.def_security_id`=258, `attr_b->size`=80, `attr_b->name_off`=72, `attr_b->flags`=1, `attr_b->id`=5. A corrupt or crafted image reaches this check with values the code never validated. Validate these fields where the structure is first read from disk and fail with a corruption error there; do not just remove the assertion. Existing validators in that module: `ntfs_check_free_space`.

Your modules (debug info): ntfs3
Other modules on these stacks (not yours, no debug info): none; 239 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 attr_data_get_block_locked [ntfs3] at attrib.c:1236
  #1 attr_data_get_block [ntfs3] at attrib.c:979
  #2 ntfs_fallocate [ntfs3] at file.c:670
  #3 vfs_fallocate
  #4 ksys_fallocate
  #5 __do_sys_fallocate
  #6 __se_sys_fallocate
  #7 __x64_sys_fallocate
  #8 do_syscall_x64
  #9 do_syscall_64
  #10 entry_SYSCALL_64
  #11 0x41d54d

### Tasks worth a look
`repro` (pid 372), crashed here:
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
  ... 15 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
