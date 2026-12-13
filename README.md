# crashwhy: a visual crash dump viewer that Claude can drive

Open a crash dump in your browser and see what happened: which thread died, what it was
doing, what the memory around the fault looks like, and which bytes are damaged. It reads
**Windows user-mode, Windows kernel, Linux core and Linux vmcore** dumps, from one tool.

It is also an MCP server. Connect it to Claude (or any MCP client), ask "why did this
crash?", and watch the model move the viewer to the thread, frame and memory it is talking
about, with every command it ran and every claim it made shown next to the evidence.

![Exploring a Linux core: crash map, stack, source, memory, WinDbg commands](docs/assets/readme/demo-explore.gif)

> Windows: download one file, [`crashwhy.exe`](https://github.com/jhtrace/crashwhy/releases/latest/download/crashwhy.exe),
> and drop a `.dmp` on it. No Python needed.

## Why

Reading a crash dump in a text debugger means typing commands, scrolling through dozens of
threads, and keeping the picture in your head. This tool draws that picture for you:

- **Crash map first.** The Overview shows the whole system at a glance (kernel, process,
  your modules, vendor modules, threads) with the faulting part outlined in red, and memory
  drawn as an actual address layout: the block, where it ends, and the bytes written past it.
- **Every claim is labeled.** Each step on the map is marked as *read from the dump*,
  *read from the code*, or *inferred, check it*, so you know what to verify.
- **Still a real debugger underneath.** `cdb`, `kd`, `gdb` or `drgn` runs behind the page.
  The Console takes any debugger command, and on Linux dumps it also understands the WinDbg
  commands you already know (`k`, `~`, `r`, `u`, `db`, `dps`, `dt`, `dx`, `lm`, `!analyze`...).

## What is on the page

A debugger-style workspace: start it empty and pick a dump with **File > Open** (path, folder
browser, or recent dumps), then read it in docked windows that are all on screen at once. Drag
tabs to regroup or split windows, drag the gaps to resize, close and reopen them from the
**View** ribbon; the layout is kept for the next run.

| Window | What you get |
| :----- | :----------- |
| **Crash map** | Crash map (2D, or 3D if you like), the cause in one paragraph, damaged memory drawn to scale |
| **Threads**, **Stack** | Every thread with a one-line role ("waiting on a condition variable", "got SIGABRT"), and the picked thread's stack |
| **Locals**, **Registers**, **Disassembly**, **Source** | The selected frame, updated as you click frames |
| **Watch** | Expressions you add, read again in every frame you select |
| **Memory** | Hex view of any address or expression (`@rsp`, a symbol), what that address is (module, heap block, stack, pool), damaged ranges colored, or pointers with their symbols |
| **Script** | Debugger commands, one per line, run in order |
| **Reports** | `!analyze -v` on Windows, plus locks, heaps, handles, processes, per-CPU state, kernel log, blocked tasks |
| **Modules** | The loaded module list |
| **Command** | Any debugger command at a prompt; WinDbg syntax on Linux too |
| **Notes** | Your own notes on the dump, kept across runs |
| **Claude** | What the AI found and every command it ran, when an MCP client drives the session |

| Windows user-mode | Windows kernel |
| :---: | :---: |
| ![](docs/assets/readme/windows-user-overview.png) | ![](docs/assets/readme/windows-kernel-overview.png) |
| **Linux core** | **Linux vmcore** |
| ![](docs/assets/readme/linux-core-overview.png) | ![](docs/assets/readme/linux-kernel-overview.png) |

## Let Claude drive it

![Claude drives the viewer: thread, frame, memory, findings](docs/assets/readme/demo-claude.gif)

Add the server to Claude Desktop (`%APPDATA%\Claude\claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "crashwhy": { "command": "C:\\tools\\crashwhy.exe", "args": [] }
  }
}
```

or VS Code (`.vscode/mcp.json`):

```json
{
  "servers": {
    "crashwhy": { "type": "stdio", "command": "C:\\tools\\crashwhy.exe", "args": [] }
  }
}
```

Then ask:

```text
Open C:\dumps\app.dmp in the viewer and find out why it crashed. Source is in C:\src\app.
```

The page and the model share one debugger session:

- the model calls `open_viewer`, then `viewer_show` to move the page to the thread, frame,
  address or report it is discussing;
- `viewer_note` puts each finding under **Claude**, tagged *dump*, *code* or *inferred*, with
  links to the evidence;
- `viewer_state` lets it see what you are looking at, so "why is this frame here?" just works.

The `investigate` prompt sets up this way of working.

A note on expectations: in our own tests on real-world bugs, the AI found the root cause about
as often with this tool as with a plain debugger connection. The point of the viewer is not a
smarter model; it is that you can **check** the model's answer in seconds instead of
re-reading raw debugger output.

## Install

### Windows (installer, desktop app)

1. Download `crashwhy-setup-<version>.exe` from the
   [latest release](https://github.com/jhtrace/crashwhy/releases/latest) and run it. It installs
   for your user only, with no admin prompt.
2. Start **crashwhy** from the Start menu, or double-click a `.dmp` file.

This is a native Windows program, not a browser page: the same windows (Analysis, Command,
Threads, Stack, Locals, Watch, Registers, Disassembly, Source, Memory, Modules, Reports,
Script, Notes) dock, tab and float the way a desktop debugger's do, and the layout is kept
between runs. It also installs `crashwhy.exe`, the command-line server below, for AI clients.

### Windows (one file)

1. Download [`crashwhy.exe`](https://github.com/jhtrace/crashwhy/releases/latest/download/crashwhy.exe).
2. Double-click it and open a dump from **File > Open**, or drop a dump on it. The viewer opens in your browser.

Two things to know:

- **SmartScreen will warn you.** The exe is not code-signed yet. Click *More info* then
  *Run anyway*, or check the file against the `.sha256` published with each release.
- **It installs WinDbg on first use.** Windows dumps are read by Microsoft's debugger.
  Microsoft lets the debug engine be redistributed but not the extensions that provide
  `!analyze` and the kernel commands, so instead of shipping a crippled engine, the exe offers
  to install WinDbg from Microsoft with `winget` the first time you open a Windows dump (press
  Enter to accept). `crashwhy install-debugger` does the same on its own.

### Linux (and Linux dumps)

Needs Python 3.10+, [uv](https://docs.astral.sh/uv/) and `gdb`. `drgn` (for vmcores) is
installed with it.

```bash
uv tool install "git+https://github.com/jhtrace/crashwhy"
crashwhy view ./core --executable ./myapp --source-dir ./src
crashwhy view /var/crash/vmcore --vmlinux /usr/lib/debug/boot/vmlinux-$(uname -r)
```

### Options for `view`

| Option | Meaning |
| :----- | :------ |
| `--source-dir DIR` | Where your source lives (repeatable) |
| `--symbols PATH` | Symbol path (Windows) or shared library folder (Linux core) |
| `--executable FILE` | The program a Linux core came from |
| `--vmlinux FILE` | Kernel debug image for a vmcore |
| `--kind cdb\|kd\|gdb\|drgn` | Override the detected dump kind |
| `--port N`, `--no-browser` | Where to listen; print the address instead of opening a browser |

The page listens on `127.0.0.1` only, behind a random token, and serves your source files
only, never other files on the machine. Nothing is uploaded anywhere unless you connect an
AI client yourself.

## Limits

- Dumps are snapshots: no stepping, breakpoints or `g`. The console says so.
- The exe is Windows-only. Linux dumps are opened on Linux.
- "Inferred" steps on the crash map are heuristics. Treat them as a lead, not a verdict.
- Not code-signed yet (see above).

## MCP tools

Besides the viewer tools (`open_viewer`, `viewer_show`, `viewer_note`, `viewer_state`), the
server keeps the debugger tools: `open_cdb_dump`, `open_kd_dump`, `open_core_dump`,
`open_vmcore`, `run_cdb_command`, `run_kd_command`, `run_gdb_command`, `run_drgn_command`,
`draw_crash_map`, live remote and kernel sessions, and multi-dump triage. See
[docs/reference/tools.md](docs/reference/tools.md).

## Related

- **[svnscha/mcp-windbg](https://github.com/svnscha/mcp-windbg)**: the MCP server this project
  started from (MIT). The viewer, crash map, Linux support and single exe are added here.
  The Python package inside is still called `mcp_windbg`, and the `mcp-windbg` command and
  `mcp-windbg.exe` download keep working as aliases.
- **Microsoft's WinDbg MCP**: built into WinDbg 1.2610+, for chatting with a live WinDbg
  session from VS Code / Copilot. Use it if you want AI inside WinDbg itself; use this if you
  want a visual view, Linux dumps, or another MCP client.

## Other tools

By the same author: [buildwhy](https://github.com/jhtrace/buildwhy) tells you why the clean build of a CMake project is slow and what to fix first, and [pdbtop](https://github.com/jhtrace/pdbtop) shows where a running Windows program spends CPU and memory, by function and source line.

## License

MIT. Copyright (c) 2025 Sven Scharmentke, 2026 jhtrace; see [LICENSE](LICENSE).
