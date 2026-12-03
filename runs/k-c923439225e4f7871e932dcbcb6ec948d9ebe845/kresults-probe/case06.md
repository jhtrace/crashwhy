provided file /home/runner/work/mcp-windbg/mcp-windbg/kcases/case06/fabplug.ko did not match any loaded modules; ignoring
## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: Fatal exception

Kernel log: `BUG: unable to handle page fault for address: 0000000040027b60`
Panicking task: `fab_billing` (pid 87)

### Most likely cause
- **Our code changed its own machine code:** `compute_fee` (fabnet.c:422) calls `rate_for`, but the CPU went to 0x40027b60. `rate_for` is at 0xffffffffc0027b60; the call's 32-bit offset in memory is 0x7fffffc4 instead of 0xffffffc4, one bit (bit 31) different. The code in memory was changed after it was loaded: a memory error, or something writing over the module's code. `warm_caches` (fabnet.c:437) takes the address of `compute_fee` as data (not to call it) and writes bytes through it. That is the writer to fix.

Your modules (debug info): fabnet, fabplug
Other modules (not yours, no debug info): contosoflt

### Stack of the crashing task (from the faulting instruction)
  #0 0x40027b60
  #1 0xf000ff53f000e2c3

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
