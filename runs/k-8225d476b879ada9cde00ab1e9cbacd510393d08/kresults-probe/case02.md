provided file /home/runner/work/mcp-windbg/mcp-windbg/kcases/case02/fabplug.ko did not match any loaded modules; ignoring
## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: Fatal exception in interrupt

Kernel log: `BUG: TASK stack guard page was hit at 000000009993c6db (stack is 0000000068ca06c5..00000000041c8989)`
Panicking task: `fab_tree` (pid 88)

### Most likely cause
- Nothing conclusive was found automatically. Read the stacks below and the kernel log (`dmesg` in the debugger).

Your modules (debug info): fabnet, fabplug
Other modules (not yours, no debug info): contosoflt

### Stack of the crashing task (from the faulting instruction)
  #0 sum_metrics [fabnet] at fabnet.c:467
  #1 sum_metrics [fabnet] at fabnet.c:473
  #2 sum_metrics [fabnet] at fabnet.c:473
  #3 sum_metrics [fabnet] at fabnet.c:473
  #4 sum_metrics [fabnet] at fabnet.c:473
  #5 sum_metrics [fabnet] at fabnet.c:473
  #6 sum_metrics [fabnet] at fabnet.c:473
  #7 sum_metrics [fabnet] at fabnet.c:473
  #8 sum_metrics [fabnet] at fabnet.c:473
  #9 sum_metrics [fabnet] at fabnet.c:473
  #10 sum_metrics [fabnet] at fabnet.c:473
  #11 sum_metrics [fabnet] at fabnet.c:473
  #12 sum_metrics [fabnet] at fabnet.c:473
  #13 sum_metrics [fabnet] at fabnet.c:473
  ... 494 more

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
