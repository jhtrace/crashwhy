## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `WARNING: CPU: 3 PID: 397 at fs/udf/inode.c:2097 __udf_add_aext+0x155/0x170 [udf]`
Panicking task: `repro` (pid 397)

### Most likely cause
- **Assertion failed (WARN_ON/WARN()):** the check in `__udf_add_aext` at fs/udf/inode.c:2097 fired and panicked the machine (panic_on_warn). Values at the check: in `__udf_add_aext`: epos->offset=504, eloc->logicalBlockNum=65, eloc->partitionReferenceNum=0, elen=3221225984, inc=0; in `udf_setup_indirect_aext`: block=65, adsize=8, err=0; in `udf_add_aext`: elen=3221224960, inc=1, err=0. Some of these are on-disk fields (little/big-endian types), so they came from the storage image as written: `aed->descTag.tagIdent`=258, `aed->descTag.descVersion`=2, `aed->descTag.tagSerialNum`=1, `aed->descTag.descCRC`=0, `aed->descTag.descCRCLength`=0, `aed->descTag.tagLocation`=65. A corrupt or crafted image reaches this check with values the code never validated. Validate these fields where the structure is first read from disk and fail with a corruption error there; do not just remove the assertion. Existing validators in that module: `udf_check_anchor_block`, `udf_verify_domain_identifier`, `udf_verify_fi`.

Your modules (debug info): udf
Other modules on these stacks (not yours, no debug info): none; 263 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 __udf_add_aext [udf] at inode.c:2097
  #1 udf_setup_indirect_aext [udf] at inode.c:2060
  #2 udf_add_aext [udf] at inode.c:2150
  #3 udf_do_extend_file [udf] at inode.c:599
  #4 inode_getblk [udf] at inode.c:851
  #5 udf_map_block [udf] at inode.c:392
  #6 __udf_get_block [udf] at inode.c:476
  #7 __block_write_begin_int
  #8 block_write_begin
  #9 udf_write_begin [udf] at inode.c:261
  #10 generic_perform_write
  #11 udf_file_write_iter [udf] at file.c:111
  #12 call_write_iter
  #13 new_sync_write
  ... 9 more

### Tasks worth a look
`repro` (pid 397), crashed here:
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
  ... 23 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
