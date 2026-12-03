provided file /home/runner/work/mcp-windbg/mcp-windbg/kcases/case01/fabplug.ko did not match any loaded modules; ignoring
## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: Fatal exception in interrupt

Kernel log: `BUG: TASK stack guard page was hit at 00000000182ce247 (stack is 000000006498da83..000000004b171257)`
Panicking task: `fab_tree` (pid 86)

### Most likely cause
- **Kernel stack overflow from recursion:** `sum_metrics` calls itself 504 times on the stack of `fab_tree` (pid 86) until the stack guard page was hit. The first call is in `tree_thread` (fabnet.c:505), on `g_route_root`. Walking `g_route_root` finds a cycle: g_route_root -> child[0] -> child[1] -> child[1], which points back to g_route_root (0xffff911881a1bee0). A walk that follows the links never reaches the end, so the recursion has no bottom. The link that closes the loop (`child[1]`) is written by `merge_default_route` (fabnet.c:492) (called by `tree_thread` (fabnet.c:503)).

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
