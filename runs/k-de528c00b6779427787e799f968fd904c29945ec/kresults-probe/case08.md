provided file /home/runner/work/mcp-windbg/mcp-windbg/kcases/case08/fabplug.ko did not match any loaded modules; ignoring
## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: Fatal exception

Kernel log: `general protection fault, probably for non-canonical address 0x736c742037302d9a: 0000 [#1] PREEMPT SMP NOPTI`
Panicking task: `fab_cache` (pid 86)

### Most likely cause
- **Bad pointer:** `trim_cache` used the address 0x736c742037302d9a, which is not a valid kernel address. Its bytes are text (".-07 tls"), so the pointer was overwritten by, or read from, a string.
- **Where the text comes from:** it is part of "FABNET/2.1 route=EU-WEST-3 stats=on build=2026.11.30-rc4 node=fab-07 tls=on ok" (79 bytes with its NUL), the string `g_banner` in `fabnet`. It is used by `send_hello` (fabnet.c:74) (which passes it to `build_frame`).
- **Overrun of a slab object:** `g_frames[0]` points to a 64-byte object of cache `fab_frames` at 0xff30d26dc1e34000 that holds a 79-byte string (with its NUL), so the copy ran 15 bytes into the next object, whose first fields (a list pointer, ...) were overwritten. The text is written by `send_hello` (fabnet.c:74). Bound the copy by the object size, or allocate the object from the text's length.

Your modules (debug info): fabnet, fabplug
Other modules (not yours, no debug info): contosoflt

### Stack of the crashing task (from the faulting instruction)
  #0 trim_cache [fabnet] at fabnet.c:93
  #1 cache_thread [fabnet] at fabnet.c:109
  #2 kthread
  #3 ret_from_fork
  #4 ret_from_fork_asm

### Tasks worth a look
`fab_cache` (pid 86), crashed here:
  #0 iowrite8
  #1 pvpanic_send_event
  #2 pvpanic_panic_notify
  #3 notifier_call_chain
  #4 atomic_notifier_call_chain
  #5 panic
  #6 oops_end
  #7 __exc_general_protection
  #8 exc_general_protection
  #9 asm_exc_general_protection
  #10 trim_cache [fabnet] at fabnet.c:92
  #11 cache_thread [fabnet] at fabnet.c:109
  #12 kthread
  #13 ret_from_fork
  ... 1 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
