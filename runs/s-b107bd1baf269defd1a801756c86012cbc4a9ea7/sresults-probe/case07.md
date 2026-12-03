## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: Fatal exception

Kernel log: `Oops: general protection fault, probably for non-canonical address 0xdffffc0000000000: 0000 [#1] SMP KASAN NOPTI`
Panicking task: `repro` (pid 374)

### Most likely cause
- **NULL pointer:** reading 0x0 in `dummy_udc_start` (dummy_hcd.c:1022). Pointer variables that are NULL at this point: `dum_hcd`. Find the path that reaches here without setting it (for example a loop that never ran, or an empty or corrupt structure).

Your modules (debug info): dummy_hcd
Other modules on these stacks (not yours, no debug info): raw_gadget; 238 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 dummy_udc_start [dummy_hcd] at dummy_hcd.c:1022
  #1 usb_gadget_udc_start_locked
  #2 gadget_bind_driver
  #3 call_driver_probe
  #4 really_probe
  #5 __driver_probe_device
  #6 driver_probe_device
  #7 __driver_attach
  #8 bus_for_each_dev
  #9 bus_add_driver
  #10 driver_register
  #11 usb_gadget_register_driver_owner
  #12 0xffffffffc2f6f05a [raw_gadget]
  #13 vfs_ioctl
  ... 7 more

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
  #9 oops_end
  #10 __exc_general_protection
  #11 exc_general_protection
  #12 asm_exc_general_protection
  #13 dummy_udc_start [dummy_hcd] at dummy_hcd.c:1022
  ... 20 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
