# Explore a dump in the browser

`mcp-windbg view` opens a dump in a local browser page, so you can look around it yourself:
the crash map, every thread's stack, memory, modules, and a debugger console.

```bash
mcp-windbg view C:\dumps\app.dmp --source-dir C:\src\app
```

The kind of dump is read from its first bytes, and the matching debugger runs behind the page:

| Dump | Debugger |
| :--- | :------- |
| Windows user-mode (mini or full) | `cdb.exe` |
| Windows kernel | `kd.exe` |
| Linux core | `gdb` |
| Linux vmcore | `drgn` |

## What is on the page

- **Overview**: the [crash map](../reference/tools.md#draw_crash_map), with the module and threads the cause points at in red. Click a thread or an address to open it in the other tabs.
- **Threads**: each thread's stack. Click a frame for its variables, source lines, registers and the disassembly around it.
- **Memory**: bytes at any address, what that address is (module, heap, stack, pool), and the damaged parts the triage found, colored.
- **Reports**: the debugger's automatic analysis (`!analyze -v` on Windows) and common reports: locks, heaps, handles, processes, what each CPU was running, the kernel log, blocked tasks.
- **Modules** and **Console**: the module list, and any debugger command.

## WinDbg commands on Linux dumps

On a Linux core or vmcore the console also reads WinDbg commands and runs them as gdb or drgn:
`k`, `~`, `~Ns`, `.frame`, `dv`, `r`, `u`, `ub`, `uf`, `db`/`dd`/`dq`/`dps`/`da`, `dt`, `dx`, `?`,
`lm`, `ln`, `x`, `!address`, `!analyze` and `s`. Native gdb commands and drgn Python work as typed.

Going, stepping and breakpoints (`g`, `p`, `t`, `bp`) do not apply to a dump; the console says so.

## Options

| Option | Meaning |
| :----- | :------ |
| `--kind cdb\|kd\|gdb\|drgn` | Override the detected dump kind. |
| `--source-dir DIR` | Where your source lives. Repeat for more folders. |
| `--symbols PATH` | Symbol path (Windows) or shared library folder (Linux core). |
| `--executable FILE` | The program a Linux core came from. |
| `--vmlinux FILE` | Kernel debug image for a vmcore. |
| `--port N` | Port to listen on (default: a free one). |
| `--no-browser` | Print the address instead of opening the browser. |

!!! note
    The page listens on `127.0.0.1` only, and its address carries a random token. It shows
    source files only, never other files on the machine.
