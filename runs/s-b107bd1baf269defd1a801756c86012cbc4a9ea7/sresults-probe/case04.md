## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: Fatal exception

Kernel log: `kernel BUG at net/socket.c:778!`
Panicking task: `repro` (pid 371)

### Most likely cause
- **Assertion failed (BUG_ON/BUG()):** the check in `sock_sendmsg_nosec` at net/socket.c:778 fired. Values at the check: in `sock_sendmsg_nosec`: sock->state=1, sock->type=3, sock->flags=0, msg->msg_namelen=0, msg->msg_inq=0, msg->msg_flags=0, msg->msg_controllen=0; in `sock_sendmsg_nosec`: ret=-529.

Your modules (debug info): none found next to the dump
Other modules on these stacks (not yours, no debug info): none; 240 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 sock_sendmsg_nosec
  #1 sock_sendmsg_nosec
  #2 __sock_sendmsg
  #3 sock_write_iter
  #4 new_sync_write
  #5 vfs_write
  #6 ksys_write
  #7 do_syscall_x64
  #8 do_syscall_64
  #9 entry_SYSCALL_64
  #10 0x41205d

### Tasks worth a look
`repro` (pid 371), crashed here:
  #0 __outb
  #1 iowrite8
  #2 pvpanic_send_event
  #3 pvpanic_send_event
  #4 pvpanic_panic_notify
  #5 notifier_call_chain
  #6 atomic_notifier_call_chain
  #7 vpanic
  #8 panic
  #9 oops_end
  #10 do_trap_no_signal
  #11 do_trap
  #12 do_error_trap
  #13 handle_invalid_op
  ... 13 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
