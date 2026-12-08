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

## Investigate with Claude

Connect the MCP server to Claude Desktop or VS Code (see [Client configuration](../reference/clients.md)),
then ask:

```text
Open C:\dumps\app.dmp in the viewer and find out why it crashed. Source is in C:\src\app.
```

The model opens the dump and calls [`open_viewer`](../reference/tools.md#open_viewer). From then on
the page and the model share one debugger:

- Every command the model runs shows under **Claude**, with its output.
- The model moves the page to the thread, frame, address or report it is talking about.
- Each finding appears under **Claude** marked as read from the dump, read from the code, or
  inferred, with links to the evidence.
- Ask about what is on screen ("why is this frame here?") and the model reads what you are looking at.

The [`investigate`](../reference/prompts.md#investigate) prompt sets up this way of working.

## Without Python

`mcp-windbg.exe` is the same program as one file. Download the newest build from
[the latest release](https://github.com/jhtrace/mcp-windbg/releases/latest/download/mcp-windbg.exe).
Drop a dump on it, or double-click it and pick one.

Windows dumps are read by Microsoft's debugger (WinDbg). When it is missing, the exe offers to
install it from Microsoft with winget the first time you open a Windows dump; press Enter to
accept. `mcp-windbg install-debugger` does the same on its own. Microsoft allows the debug
engine to be redistributed but not the extensions that carry `!analyze` and the kernel commands,
which is why the exe installs WinDbg instead of carrying it.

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
