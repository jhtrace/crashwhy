# Explore a dump in the browser

`crashwhy view` opens a debugger-style workspace in a local browser page, so you can look
around a dump yourself: the crash map, every thread's stack, memory, modules, and a debugger
command window, each in its own window you can arrange. For the same windows without a browser,
use the [desktop app](desktop-app.md).

```bash
crashwhy view                                          # start empty, then File > Open
crashwhy view C:\dumps\app.dmp --source-dir C:\src\app   # open this dump straight away
```

Started without a dump, the page opens on **File > Open**: type or paste a path, browse the
folders on this machine, or pick one of the recent dumps (each reopens with the source and
symbol options it had). Opening another dump later replaces the one that is open, and
**File > Close dump** returns to the empty workspace.

The kind of dump is read from its first bytes, and the matching debugger runs behind the page:

| Dump | Debugger |
| :--- | :------- |
| Windows user-mode (mini or full) | `cdb.exe` |
| Windows kernel | `kd.exe` |
| Linux core | `gdb` |
| Linux vmcore | `drgn` |

## What is on the page

A ribbon (File, Home, View, Memory, Analysis) sits over a set of docked windows that are all
visible at once:

- **Crash map**: the [crash map](../reference/tools.md#draw_crash_map), with the module and threads the cause points at in red. Click a thread or an address to open it in the other windows.
- **Threads** and **Stack**: every thread, and the stack of the one you pick. The stack comes from the triage's own read, so it shows at once; **Read the whole stack** asks the debugger for every frame.
- **Locals**, **Registers**, **Disassembly** and **Source**: the selected frame, updated as you click frames. Registers show as a grid; each value opens in Memory. Disassembly also takes an address of its own (untick **Follow the selected frame**).
- **Watch**: expressions you add (`this->m_count`, `@rsp`, a global), read again in every frame you select.
- **Memory**: bytes at any address, what that address is (module, heap, stack, pool), and the damaged parts the triage found, colored. **Pointers + symbols** shows the range as pointer-sized values with what each points at, as `dps` does.
- **Script**: debugger commands, one per line, run in order into Command, and kept for the next run.
- **Reports**: the debugger's automatic analysis (`!analyze -v` on Windows) and common reports: locks, heaps, handles, processes, what each CPU was running, the kernel log, blocked tasks.
- **Modules** and **Command**: the module list, and any debugger command at a prompt.
- **Notes**: your own notes on the dump, kept across runs.

The address boxes (Memory, Disassembly, and the Memory ribbon) take more than hex: a register
(`@rsp`), a symbol (`app!g_cache`), or on Windows any expression `?` reads, such as
`poi(@rsp+8)`. They are worked out in the frame selected in Stack.

Windows read only while they are on screen, and a frame's answers are kept, so a hidden window
costs the debugger nothing and going back to a frame is instant. **Quick commands** on the Home
ribbon run `k`, `r`, `~`, `lm`, `.lastevent` and `!analyze -v` in Command.

Going, stepping, breakpoints and time travel are for a live target; a dump is a snapshot, so the
ribbon leaves them out.

Arrange the windows the way you like:

- Drag a tab into the middle of another window to put them together, or onto an edge to split that window.
- Drag the gaps between windows to resize them.
- Close a window with its `x`; reopen it from the **View** ribbon.
- Maximize a window with its square button, by double-clicking its tab bar, or with `Ctrl+Shift+M`.

The layout and theme are kept for the next run; **Reset layout** puts every window back.
`Ctrl+O` opens a dump, `F6` goes to the command prompt, and `Ctrl+G` to a memory address.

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

`crashwhy.exe` is the same program as one file. Download the newest build from
[the latest release](https://github.com/jhtrace/crashwhy/releases/latest/download/crashwhy.exe).
Double-click it to start the workspace and open a dump from **File > Open**, or drop a dump on
it to open that dump straight away.

Windows dumps are read by Microsoft's debugger (WinDbg). When it is missing, the exe offers to
install it from Microsoft with winget the first time you open a Windows dump; press Enter to
accept. `crashwhy install-debugger` does the same on its own. Microsoft allows the debug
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
| (no dump) | Start with an empty workspace and open a dump from the page. |
| `--kind cdb\|kd\|gdb\|drgn` | Override the detected dump kind. |
| `--source-dir DIR` | Where your source lives. Repeat for more folders. |
| `--symbols PATH` | Symbol path (Windows) or shared library folder (Linux core). |
| `--executable FILE` | The program a Linux core came from. |
| `--vmlinux FILE` | Kernel debug image for a vmcore. |
| `--port N` | Port to listen on (default: a free one). |
| `--no-browser` | Print the address instead of opening the browser. |

!!! note
    The page listens on `127.0.0.1` only, and its address carries a random token. It shows
    source files only, never other files on the machine. The Open dialog lists folder and file
    names to pick a dump from; it does not read their contents.
