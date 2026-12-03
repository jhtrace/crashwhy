## Kernel crash triage: Linux 7.2.0, Kernel panic - not syncing: Fatal exception

Kernel log: `Oops: general protection fault, probably for non-canonical address 0xdffffc0000000003: 0000 [#1] SMP KASAN NOPTI`
Panicking task: `repro` (pid 371)

### Most likely cause
- **NULL pointer dereference** at 0x18 in `i915_pci_probe`, not in your modules.

Your modules (debug info): none found next to the dump
Other modules on these stacks (not yours, no debug info): none; 240 more loaded

### Stack of the crashing task (from the faulting instruction)
  #0 i915_pci_probe
  #1 local_pci_probe
  #2 pci_call_probe
  #3 __pci_device_probe
  #4 pci_device_probe
  #5 call_driver_probe
  #6 really_probe
  #7 __driver_probe_device
  #8 device_driver_attach
  #9 bind_store
  #10 kernfs_fop_write_iter
  #11 new_sync_write
  #12 vfs_write
  #13 ksys_write
  ... 4 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).
