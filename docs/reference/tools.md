# Tools

The server exposes these MCP tools. You rarely name them directly, the model picks the right
one from your request, but this is the precise contract for each.

| Tool | Purpose |
| --- | --- |
| [`list_dumps`](#list_dumps) | List crash dump files in a directory. |
| [`open_cdb_dump`](#open_cdb_dump) | Open a dump and run the standard triage commands (`cdb.exe`). |
| [`open_cdb_remote`](#open_cdb_remote) | Attach to a user-mode remote debug server (`-remote`). |
| [`open_kd_session`](#open_kd_session) | Attach to a kernel debugging target (`-k`, `kd.exe`). |
| [`open_kd_dump`](#open_kd_dump) | Open a kernel crash dump and run the standard triage commands (`kd.exe`). |
| [`run_cdb_command`](#run_cdb_command) | Run a command on a user-mode (cdb) session. |
| [`run_kd_command`](#run_kd_command) | Run a command on a kernel (kd) session. |
| [`triage_threads`](#triage_threads) | Summarize every thread of a user-mode session (grouped, ranked, with lock owners), or explain a kernel dump. |
| [`draw_crash_map`](#draw_crash_map) | Draw a session's triage as one offline HTML page: where the problem sits, memory, stacks and a step-by-step story. |
| [`open_viewer`](#open_viewer) | Show a dump session in the dump viewer, on the same debugger. |
| [`viewer_show`](#viewer_show) | Move the user's viewer to a thread and frame, an address, a report or a finding. |
| [`viewer_note`](#viewer_note) | Put a finding, with its evidence, on the user's viewer. |
| [`viewer_state`](#viewer_state) | Read what the user is looking at in the viewer. |
| [`close_cdb_session`](#close_cdb_session) | Close a user-mode session. |
| [`close_kd_session`](#close_kd_session) | Close a kernel session. |
| [`send_ctrl_break`](#send_ctrl_break) | Break into a running target. |
| [`wait_for_break`](#wait_for_break) | Wait for a resumed target to stop. |
| [`read_debugger_log`](#read_debugger_log) | Read a session's debugger log (needs `--log-dir`). |

## Sessions and session ids

Every `open_*` tool starts a debugger process and returns an opaque **`session_id`** on the
first line of its output, for example:

```
session_id: cdb-1a2b3c4d
```

Pass that id to every follow-up call for the session - `run_*`, `close_*`, `send_ctrl_break`,
and `wait_for_break`. Sessions are persistent (the `cdb.exe`/`kd.exe` process stays alive between
calls), and several can be open at once, so you can compare dumps side by side. Close sessions
when you finish to free resources.

User-mode targets (dumps and `-remote`) run under **`cdb.exe`** and use the `cdb` tools; kernel
targets and kernel dumps run under **`kd.exe`** and use the `kd` tools. The id itself is prefixed (`cdb-…` /
`kd-…`), and the server rejects a mismatch - calling [`run_kd_command`](#run_kd_command) with a
`cdb` id returns a tool error telling you which tool to use.

## Timeouts

Each `open_*` / `run_*` call accepts an optional `timeout_seconds` to override the default for
that call. Defaults: `open_cdb_dump` and `open_kd_dump` 180s (they run `!analyze -v`), connects 60s,
`run_cdb_command` 60s, `run_kd_command` 120s (kernel memory reads over KDNET can be slow). The
server-wide [`--timeout`](cli.md) is a floor for these. On a **live** session (remote or
kernel) a command that outruns its timeout is broken into with CTRL+BREAK and the session is
resynchronized, so a slow command reports a timeout instead of wedging the session.

---

## list_dumps

List crash dump files in a directory.

| Parameter | Required | Description |
| --- | --- | --- |
| `directory_path` | no | Directory to search. Defaults to the configured local crash dump location. |
| `recursive` | no | Search subdirectories as well. Defaults to `false`. |

Used by [Triage multiple dumps](../scenarios/triage.md).

---

## open_cdb_dump

Open a user-mode crash dump and run the common analysis commands (`.lastevent`, `!analyze -v`,
and optionally stack, modules, threads). Returns a `session_id`. For a kernel dump from a
bugcheck use [`open_kd_dump`](#open_kd_dump).

| Parameter | Required | Description |
| --- | --- | --- |
| `dump_path` | yes | Path to the `.dmp` file. |
| `include_stack_trace` | no | Include the stack trace (`kb`). Defaults to `false`. |
| `include_modules` | no | Include loaded module information (`lm`). Defaults to `false`. |
| `include_threads` | no | Include thread information (`~`). Defaults to `false`. |
| `symbols_path` | no | Extra symbol search path. |
| `timeout_seconds` | no | Override the open/analysis timeout (default 180s). |

Used by [Analyze a crash dump](../scenarios/crash-dump.md).

---

## open_cdb_remote

Attach to a user-mode remote debug server (a `cdb`/WinDbg `-server`), launched with `-remote`.
Returns a `session_id`. For kernel targets use [`open_kd_session`](#open_kd_session) instead:
`-remote` cannot drive a kernel cable.

**Before starting an unattended server**, use `cdb -server tcp:port=5005 -noio <program>`
(`-server` and its transport first). CDB 10.0.29661.1004 with NUL/EOF stdin
(`NUL`, `/dev/null`, `subprocess.DEVNULL`, or a closed input pipe) can exhaust
Windows nonpaged pool and freeze the host. `-noio` disables local console I/O;
use the remote client for commands and output. Arrange cleanup before launching
and record the spawned server PID. `close_cdb_session` closes only the MCP client, not
the external server. Stop only servers you started; leave pre-existing servers
alone. See [safe server startup](../scenarios/remote-debugging.md#start-an-unattended-server-safely)
and [the CDB upstream report](https://github.com/microsoft/WinDbg-Feedback/issues/402).

If the target is running when the client attaches, the open leaves it running and returns
without triage, and the result says so under `Target State`. Init commands wait for the first
command that stops it. With `break_in: true` the open breaks in for the triage (`!peb`, `r`)
instead, and the target stays stopped until it is resumed with `g` or the session is closed.

The triage trims the environment-variable block that `!peb` prints: on a typical machine it is
hundreds of lines - most of the open's output. The result states how many variables were trimmed
and how to see them; pass `include_environment: true` or run `!peb` through `run_cdb_command`
for the full block.

| Parameter | Required | Description |
| --- | --- | --- |
| `connection_string` | yes | Remote connection string, see formats below. |
| `break_in` | no | Break into a running target for the initial triage. Defaults to `false`. |
| `include_stack_trace` | no | Include the stack trace. Defaults to `false`. |
| `include_modules` | no | Include loaded module information. Defaults to `false`. |
| `include_threads` | no | Include thread information. Defaults to `false`. |
| `include_environment` | no | Include the full `!peb` environment-variable block. Defaults to `false`: the block is trimmed, with a note stating the count. |
| `symbols_path` | no | Extra symbol search path. |
| `timeout_seconds` | no | Override the connect timeout (default 60s). |

Connection string formats:

| Transport | Example |
| --- | --- |
| TCP | `tcp:Port=5005,Server=192.168.0.100` |
| Named pipe | `npipe:Pipe=MyPipe,Server=MyServer` |
| COM | `com:Port=COM1,Baud=115200` |

Used by [Debug a remote target](../scenarios/remote-debugging.md).

---

## open_kd_session

Attach to a kernel debugging target, launched with `-k` using `kd.exe`. Waits for the target to
connect, breaks in, and returns a `session_id`. This is a different mechanism from
[`open_cdb_remote`](#open_cdb_remote): kernel debugging (`-k`) and user-mode remote debugging
(`-remote`) are not interchangeable.

| Parameter | Required | Description |
| --- | --- | --- |
| `connection_string` | yes | Kernel connection string, see formats below. |
| `include_stack_trace` | no | Include the stack trace. Defaults to `false`. |
| `include_modules` | no | Include loaded module information. Defaults to `false`. |
| `include_threads` | no | Include thread information. Defaults to `false`. |
| `symbols_path` | no | Extra symbol search path. |
| `timeout_seconds` | no | Override the connect/break-in timeout (default 60s). |

Connection string formats:

| Transport | Example |
| --- | --- |
| KDNET (network) | `net:port=50000,key=1.2.3.4` |
| Named pipe (VM) | `com:pipe,port=\\.\pipe\com_1,baud=115200,reconnect,resets=0` |
| Serial | `com:port=COM1,baud=115200` |

Pass the named-pipe path with real single backslashes. Because JSON escapes each backslash,
`\\.\pipe\com_1` is written `"\\\\.\\pipe\\com_1"` in a tool call. Do not add extra backslashes.

A timeout mentioning `no_debuggee` means the target is not transmitting on the transport (not
booted with debugging enabled, or another debugger already holds the connection - KDNET is
point-to-point). That is an environment issue, not a tool failure.

Used by [Debug a kernel target](../scenarios/kernel-debugging.md).

---

## open_kd_dump

Open a kernel-mode crash dump with `kd.exe` (`-z`) and run the common analysis commands
(`vertarget`, `!analyze -v`, and optionally stack, modules, threads), after any
[init commands](cli.md#init-commands). Returns a `kd` session id. It takes a complete, kernel, or
bitmap memory dump (`C:\Windows\MEMORY.DMP`) or a small memory dump
(`C:\Windows\Minidump\*.dmp`). A dump is static: there is nothing to break into or resume, so
[`send_ctrl_break`](#send_ctrl_break) and [`wait_for_break`](#wait_for_break) do not apply.

| Parameter | Required | Description |
| --- | --- | --- |
| `dump_path` | yes | Path to the kernel dump file. |
| `include_stack_trace` | no | Include the stack trace (`kb`). Defaults to `false`. |
| `include_modules` | no | Include loaded module information (`lm`). Defaults to `false`. |
| `include_threads` | no | Include thread information (`~`). Defaults to `false`. |
| `symbols_path` | no | Extra symbol search path. |
| `timeout_seconds` | no | Override the open/analysis timeout (default 180s). |

Used by [Analyze a crash dump](../scenarios/crash-dump.md#kernel-dumps).

---

## run_cdb_command

Run any WinDbg command on an open user-mode (cdb) session and return its output.

| Parameter | Required | Description |
| --- | --- | --- |
| `session_id` | yes | A `cdb` session id from [`open_cdb_dump`](#open_cdb_dump) or [`open_cdb_remote`](#open_cdb_remote). |
| `command` | yes | The command to run, for example `kb` or `!analyze -v`. |
| `timeout_seconds` | no | Override the command timeout (default 60s). |

---

## run_kd_command

Run any command on an open kernel (kd) session and return its output.

| Parameter | Required | Description |
| --- | --- | --- |
| `session_id` | yes | A `kd` session id from [`open_kd_session`](#open_kd_session) or [`open_kd_dump`](#open_kd_dump). |
| `command` | yes | The command to run, for example `!process 0 0` or `vertarget`. |
| `timeout_seconds` | no | Override the command timeout (default 120s). |

---

## triage_threads

Read what a dump analysis needs in one pass and return it as one short report, instead of
reading `~*k`. A process with hundreds of threads runs `~*k` past the output cap, and most of
what it prints is idle thread pool workers. This tool reads each thread's stack itself and
returns:

- first, the most likely cause in a sentence or two, when the code points to one, with the
  source lines to check it against: who stores null to the pointer a crash read, a heap block
  overrun and the copy into it, a cycle of threads waiting on locks and events, a lock taken
  and never released, a thread pool whose every worker waits inside a task, whose module is at
  fault (an unloaded DLL, another product's hook, a vendor DLL writing past the size it was
  given), use after free, a data value followed as a pointer, a wait for thread pool callbacks
  under a lock, a busy wait or an endless loop, and code in memory that differs from its file;
- the faulting thread's stack at the exception (`.ecxr`), when the dump has one, with the
  exception spelled out: the address an access violation touched and which of your variables
  held it, a call through a null pointer, a fail-fast reason (`abort()` is not reported as a
  buffer overrun), heap corruption, recursion behind a stack overflow, and for an unhandled
  C++ exception its type and `what()` message. An address that is a known fill pattern
  (`0x41414141`, `0xFEEEFEEE`, `0xCDCDCDCD` and others) is explained, and a jump into data that
  DEP stopped is named;
- threads with identical stacks collapsed into one entry with a count, for example
  `27 x idle thread pool worker`;
- each group classified by what it is waiting in: a critical section, an SRW lock, a condition
  variable, a handle, sleeping, or running. Ordinary waits (a handle, a sleep, a completion
  port) with nothing tying them to a lock take one line each;
- critical section owners from `!locks` joined to the threads waiting to enter them, any
  ownership cycle reported as a deadlock, and a lock whose owner exited called orphaned. A
  minidump holds no lock list; the waiters' stacks still name the section they wait for;
- frames in modules outside the Windows directory marked as your code (`>`), each with its
  source file and line, so an assistant that has the source opens the right line;
- the parameters and locals of your frames on the faulting thread and on the few threads
  ranked most suspicious, and the version and build time of your modules;
- who else touches what the failure points at, read from the code: the disassembly of your
  modules is searched for the global the crash read its pointer from, the lock or event a
  thread waits on, or the heap block before a damaged one, and each function that writes,
  takes, signals or copies into it is listed with the threads inside it now. This works
  without your PDBs too, with imports named from the image;
- the next commands worth running.

| Parameter | Required | Description |
| --- | --- | --- |
| `session_id` | yes | A `cdb` session id from [`open_cdb_dump`](#open_cdb_dump) or [`open_cdb_remote`](#open_cdb_remote). |
| `timeout_seconds` | no | Override the timeout for each debugger command it runs (default 60s). |

What it cannot know, it says. SRW locks do not record an owner in Windows, so threads waiting
for one are grouped and the likely holders are pointed out, never named as fact. Lock owners
need `ntdll` symbols from the Microsoft symbol server; without them the report says so and
skips the lock analysis. Without your PDBs, frames in your modules show as module+offset, the
same form `!analyze` uses. Modules other products put into the process from Program Files,
such as antivirus hooks, are listed apart and not marked as your code.
A dump taken from outside a running process (the last event is a debugger break or wake) is
treated as a hang: no thread is reported as faulting. A 32-bit process dumped by a 64-bit tool
(WOW64) shows only the 64-bit layer of each thread; the report says so first and names a
32-bit tool to take the dump with. The message of a C++ exception lives on the heap, so it
reads only from a full dump; the type reads from a minidump too.

The session is left as it was: stacks are read with `~N kn`, the exception context is reset
after `.ecxr`, the thread that was current is made current again after reading another
thread's locals, and line information (`.lines`) is switched off again at the end. On a running remote target the first command breaks in, as with
[`run_cdb_command`](#run_cdb_command). Kernel sessions are not supported.

Used by [Analyze a crash dump](../scenarios/crash-dump.md#too-many-threads).

---

### Kernel dumps

On a kd session (`open_kd_dump`) the same tool explains the blue screen instead of listing
threads. It marks which drivers are yours (their PDB is present) and which belong to another
vendor, and reports:

- a pool free that faulted on an overwritten header: the block in front of it, how far its
  contents ran past its end, and which of your functions passes that text to the copy;
- `IRQL_NOT_LESS_OR_EQUAL` from paged pool: the function that holds a spin lock across the
  call, with both lines;
- another driver faulting on an address your driver passed it: where your driver loaded it
  from, and the function that unmapped or freed it without clearing it;
- a jump into nowhere from your code: the function the call misses by one bit, and the byte
  `!chkimg` finds changed;
- an NMI hang dump: whether the NMI status reports hardware at all, and the ERESOURCE cycle
  between your threads. A minidump of a hang holds only one CPU, and the report says so.

## draw_crash_map

Write the triage of a session as one HTML page for a person to look at. It works on every
kind of session: Windows user-mode dumps (mini or full) and remote targets, Windows kernel dumps
and live kernel targets, Linux core dumps and Linux kernel dumps (vmcore). It needs no network
and no install: open it in a browser.

- At the top, the whole system in layers: the kernel, the process and its modules (yours, other
  vendors', system), and the threads. The module and the threads the cause points at are
  marked in red, so the eye goes there first; the side a dump does not hold (the kernel in a
  user-mode dump, processes in a kernel dump) is shown as such. Clicking a module or a thread
  shows it on the stacks below.
- When the triage measured memory, it is drawn as memory: for an overrun, the block, the header
  after it and the write that ran past the block's end, with addresses and sizes; for a null
  pointer, the pointer, page 0 and the offset the read went to.
- Each group of threads is a column of its stack frames, the frame it is stopped in on top.
  Quiet groups (idle pools, ordinary waits) can be shown in a second row.
- The variables, locks and heap blocks the triage followed sit above the columns, joined by a
  line to each frame that reads, writes, holds or waits for them.
- A story walks through the evidence step by step. Each step is marked by where it comes from:
  read from the dump, read from the code, or inferred. Inferred steps (the likely order of
  events, such as "thread 44 stores null, then thread 45 reads it", or the order two threads
  took two locks in) are the part to check against the source.
- Clicking a frame shows its source line, parameters and locals. A frame below the innermost
  one records a return point, so the page also marks the line above it, where the call usually is.
- 2D by default; 3D is one click away.

A user-mode Windows session reuses the result of the last `triage_threads`, or runs it; other
sessions run their triage again.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `session_id` | yes | A session from any `open_*` tool. |
| `output_path` | no | Where to write the page. Default: `crash-map-<session_id>.html` next to the dump, or in the temp folder. |
| `source_dirs` | no | Folders to find source files in when the paths in the PDB are from another machine (a build server's `D:\a\...`). Files match by name and trailing path. |
| `story` | no | The assistant's own account of what happened, in order: each step has `text` and optionally `threads`, `functions`, `objects`, `source` (`file:line`) and `title`. Drawn as AI reasoning, after the triage's steps. |
| `timeout_seconds` | no | Override the per-command timeout if the triage has to run. |

## open_viewer

Show an open session to the user in the [dump viewer](../scenarios/dump-viewer.md): the crash
map, every thread's stack with variables, source, registers and disassembly, memory, reports
and a console, in a local browser page. The page and the tools share one debugger, so every
command the model runs on the session afterwards also appears on the page, under **Claude**,
for the user to check. Works for Windows user and kernel dumps, Linux cores and vmcores.
Calling it again returns the same page; closing the session closes it.

The user's clicks can change the debugger's current thread and frame, so a model should name
the thread in its commands (`~3kn`, `thread apply 3 bt`).

| Parameter | Required | Description |
|-----------|----------|-------------|
| `session_id` | yes | A session from `open_cdb_dump`, `open_kd_dump`, `open_core_dump` or `open_vmcore`. |
| `source_dirs` | no | Folders with the source, when the paths in the symbols are from another machine. |
| `open_browser` | no | Open the page in the browser (default `true`); `false` only returns its address. |

## viewer_show

Move the viewer to what the model is talking about, with an optional one-line `message` shown
to the user.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `session_id` | yes | A session shown with `open_viewer`. |
| `view` | yes | `overview`, `thread`, `memory`, `report`, `modules`, `console` or `note`. |
| `thread`, `frame`, `function` | for `thread` | The thread as the viewer names it (thread number for cdb and gdb, pid for a vmcore, `fault` or a thread address for a kernel dump), and a frame number or function to select. |
| `address`, `length` | for `memory` | A hex address and how many bytes to show. |
| `report` | for `report` | A report id such as `analyze`, `locks`, `heap`, `running`, `log`. |
| `note` | for `note` | A finding number from `viewer_note`. |
| `message` | no | A short line shown to the user. |

## viewer_note

Put one finding on the viewer, under **Claude**, with links to the thread, frame, address or
report that shows it. `evidence` says where it comes from: `dump` (read from the dump), `code`
(read from source or disassembly) or `inferred` (reasoning the user should check). Returns the
finding's number.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `session_id` | yes | A session shown with `open_viewer`. |
| `title` | yes | The claim in one line. |
| `evidence` | yes | `dump`, `code` or `inferred`. |
| `text` | no | What shows it. Addresses become links to the memory view. |
| `thread`, `frame`, `address`, `report`, `source` | no | Where the evidence is. |

## viewer_state

What the user is looking at: the view, thread, frame, function, source line, memory address,
report, selected text and the last console command, plus the reports the page offers. A model
calls it when the user says "this" or "that frame".

| Parameter | Required | Description |
|-----------|----------|-------------|
| `session_id` | yes | A session shown with `open_viewer`. |

## close_cdb_session

Close a user-mode session and release its `cdb.exe` process. For a remote session,
this closes only the MCP client, not the external debug server. Stop any server
you started separately and verify it exited; leave pre-existing servers alone.

A remote target is left as the client found it: resumed if it was running when the client
attached, stopped if it was stopped. Closing never stops a running target.

| Parameter | Required | Description |
| --- | --- | --- |
| `session_id` | yes | The `cdb` session id to close. |
| `resume` | no | Override for a remote session: `true` lets a stopped target run again, `false` leaves it stopped. Ignored for a dump. |

---

## close_kd_session

Close a kernel session and release its `kd.exe` process. By default this **resumes the target
machine** (sends `g`) so it runs again - a kernel target left halted at a break freezes the
whole machine. Always close a kernel session when done.

| Parameter | Required | Description |
| --- | --- | --- |
| `session_id` | yes | The `kd` session id to close. |
| `resume` | no | Resume the machine on close. Defaults to `true`. Set `false` to intentionally leave it halted at the break (it stays frozen until a debugger resumes it). Ignored for a dump. |

---

## send_ctrl_break

Send a CTRL+BREAK to a live session (remote or kernel) to break into a running target. Useful
before inspecting a running remote session, or to halt a kernel target.

| Parameter | Required | Description |
| --- | --- | --- |
| `session_id` | yes | A live session id (cdb remote or kd) to break into. |

A dump session has no running target, so this returns an error for `cdb` dump ids. Used by
[Debug a remote target](../scenarios/remote-debugging.md) and
[Debug a kernel target](../scenarios/kernel-debugging.md).

---

## wait_for_break

Block until a target you resumed stops again - on a bugcheck, a breakpoint, or a CTRL+BREAK from
elsewhere - and return everything the debugger printed when it did.

| Parameter | Required | Description |
| --- | --- | --- |
| `session_id` | yes | A live session id (cdb remote or kd) whose target is running. |
| `timeout_seconds` | no | How long to wait. Defaults to 300. |

It asks the debugger rather than trusting a flag, so it is right about a target that is running
for reasons this server never caused - one resumed from the machine's own console, say. If the
target is already stopped it returns immediately. If the wait expires the target is **left
running**: wait again, or halt it with [`send_ctrl_break`](#send_ctrl_break).

---

## read_debugger_log

Return the newest lines of a session's [debugger log](cli.md#debugger-log), including output no
tool call returned, such as kernel debug prints while the target ran. Needs the server started
with `--log-dir`. The log outlives the session, so this works after `close_*` too.

| Parameter | Required | Description |
| --- | --- | --- |
| `session_id` | yes | The session whose log to read. |
| `lines` | no | How many of the newest matching lines to return, 1 to 2000. Defaults to 200. |
| `grep` | no | Only return lines containing this text, case-insensitive. |

---

## Letting the target run

`g` and its relatives (`gh`, `gn`, `gN`, `gc`, `gu`) are different from every other command: they
hand the CPU back to the target, and the debugger prints nothing more until it stops. Sent through
[`run_cdb_command`](#run_cdb_command) or [`run_kd_command`](#run_kd_command) on a live session they
return straight away, leaving the target running - they do not wait for output, and they do not
count against the command timeout.

The server confirms the debugger actually took the resume before reporting it. Two things follow.
If the target stops again immediately - a `gu` that returns in microseconds, or a breakpoint hit
at once - you get that output instead of the "target resumed" message, because it never really
left. And a [`send_ctrl_break`](#send_ctrl_break) issued in the same breath as the `g` still
reaches the target, rather than being answered by a debugger that had not read the `g` yet.

From there you have three options:

- [`wait_for_break`](#wait_for_break) - block until the target stops, and collect the bugcheck or
  breakpoint report.
- [`send_ctrl_break`](#send_ctrl_break) - halt it now.
- Just send another command. The server breaks in for you first and puts whatever the target
  printed on the way to stopping - the bugcheck banner, the breakpoint report - at the head of
  that command's output, so the reason it stopped is never lost.

Qualified and compound forms count too. `~0 g` and `~*g` resume the target, and in
`bp nt!NtCreateFile; g` the breakpoint runs first with its result returned to you - so a typo'd
symbol shows up as `Couldn't resolve error` instead of a wait for a break that can never come.
A `;` inside a quoted command string (`bp X ".echo hit; g"`) belongs to the breakpoint, not to
you, and is left alone.

Stepping commands (`p`, `t`, `pa`, `ta`, ...) are *not* in this family: they run a single
instruction or line and come back to the prompt, so they behave like any other command.

A second `g` while the target really is still running is refused rather than queued - it would
have resumed the target again the instant it stopped.

While [`wait_for_break`](#wait_for_break) is parked on a session, other calls on that **same**
session are refused immediately with a message pointing at
[`send_ctrl_break`](#send_ctrl_break); other sessions keep working normally, and closing the
session ends the wait.

---

## Common WinDbg commands

You can describe what you want instead of memorizing these, but they are handy to know. Run them
through [`run_cdb_command`](#run_cdb_command) (user mode) or [`run_kd_command`](#run_kd_command)
(kernel).

| Area | Commands |
| --- | --- |
| Stack | `k`, `kb`, `kv`, `~*k`, `.ecxr` |
| Memory | `db` / `dw` / `dd` / `dp <address>`, `!address <address>` |
| Heap | `!heap -p -a <address>`, `!heap -stat` |
| Threads | `~`, `~*k`, `!runaway`, `!locks` |
| Modules | `lm`, `lmv`, `!lmi <module>` |
| Analysis | `!analyze -v`, `.lastevent` |
| Kernel | `!process 0 0`, `!thread`, `vertarget`, `!pcr`, `lm m nt` |
