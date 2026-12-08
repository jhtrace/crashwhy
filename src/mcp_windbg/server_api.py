"""MCP tool schemas, tool descriptions, and packaged prompt handlers."""

from typing import List, Literal, Optional

from mcp.shared.exceptions import MCPError
from mcp.types import (
    GetPromptResult, ListPromptsResult, ListToolsResult, Prompt, PromptArgument,
    PromptMessage, TextContent, Tool, INVALID_PARAMS, INTERNAL_ERROR,
)
from pydantic import BaseModel, Field

from .debug_session import DEFAULT_WAIT_FOR_BREAK_TIMEOUT as WAIT_FOR_BREAK_TIMEOUT
from .prompts import load_prompt


# --- Tool parameter models ---------------------------------------------------

class ListDumps(BaseModel):
    """Parameters for listing crash dumps in a directory."""
    directory_path: Optional[str] = Field(
        default=None,
        description="Directory to search for dump files. Defaults to the configured dump path from the registry."
    )
    recursive: bool = Field(default=False, description="Search subdirectories recursively.")


class OpenCdbDump(BaseModel):
    """Parameters for opening a crash dump (user mode, cdb.exe)."""
    dump_path: str = Field(description="Path to the Windows crash dump file")
    symbols_path: Optional[str] = Field(default=None, description="Additional symbol search path for PDB resolution.")
    include_stack_trace: bool = Field(default=False, description="Include a stack trace (kb) in the initial analysis.")
    include_modules: bool = Field(default=False, description="Include loaded modules (lm) in the initial analysis.")
    include_threads: bool = Field(default=False, description="Include threads (~) in the initial analysis.")
    timeout_seconds: Optional[int] = Field(default=None, description="Override the timeout (seconds) for opening/analyzing this dump.")


class OpenCdbRemote(BaseModel):
    """Parameters for attaching to a user-mode remote debug server (-remote)."""
    connection_string: str = Field(description="Remote debug-server string, e.g. 'tcp:Port=5005,Server=192.168.0.100'")
    symbols_path: Optional[str] = Field(default=None, description="Additional symbol search path for PDB resolution.")
    include_stack_trace: bool = Field(default=False, description="Include a stack trace (kb) in the initial output.")
    include_modules: bool = Field(default=False, description="Include loaded modules (lm) in the initial output.")
    include_threads: bool = Field(default=False, description="Include threads (~) in the initial output.")
    include_environment: bool = Field(default=False, description="Include the full !peb environment-variable block in the initial output. Defaults to false: the block is trimmed, with a note stating the count and how to get it in full.")
    timeout_seconds: Optional[int] = Field(default=None, description="Override the connect timeout (seconds).")
    break_in: bool = Field(default=False, description="If the target is running when the client attaches, break into it for the initial triage and leave it stopped. By default a running target is left running and the open returns without triage.")


class OpenKdSession(BaseModel):
    """Parameters for attaching to a kernel target (-k, kd.exe)."""
    connection_string: str = Field(description="Kernel connection string: KDNET 'net:port=50000,key=1.2.3.4', named pipe 'com:pipe,port=\\\\.\\pipe\\com_1,baud=115200', or serial 'com:port=COM1,baud=115200'.")
    symbols_path: Optional[str] = Field(default=None, description="Additional symbol search path for PDB resolution.")
    include_stack_trace: bool = Field(default=False, description="Include a stack trace (kb) in the initial output.")
    include_modules: bool = Field(default=False, description="Include loaded modules (lm) in the initial output.")
    include_threads: bool = Field(default=False, description="Include threads (~) in the initial output.")
    timeout_seconds: Optional[int] = Field(default=None, description="Override the connect/break-in timeout (seconds).")


class OpenKdDump(BaseModel):
    """Parameters for opening a kernel crash dump (kd.exe)."""
    dump_path: str = Field(description="Path to the kernel-mode crash dump, e.g. C:\\Windows\\MEMORY.DMP or a file in C:\\Windows\\Minidump")
    symbols_path: Optional[str] = Field(default=None, description="Additional symbol search path for PDB resolution.")
    include_stack_trace: bool = Field(default=False, description="Include a stack trace (kb) in the initial analysis.")
    include_modules: bool = Field(default=False, description="Include loaded modules (lm) in the initial analysis.")
    include_threads: bool = Field(default=False, description="Include threads (~) in the initial analysis.")
    timeout_seconds: Optional[int] = Field(default=None, description="Override the timeout (seconds) for opening/analyzing this dump.")


class RunCdbCommand(BaseModel):
    """Parameters for running a command on a user-mode (cdb) session."""
    session_id: str = Field(description="A cdb session_id returned by open_cdb_dump or open_cdb_remote.")
    command: str = Field(description="WinDbg/CDB command to execute (e.g. 'kb', 'lm', '!analyze -v').")
    timeout_seconds: Optional[int] = Field(default=None, description="Override the command timeout (seconds).")


class RunKdCommand(BaseModel):
    """Parameters for running a command on a kernel (kd) session."""
    session_id: str = Field(description="A kd session_id returned by open_kd_session or open_kd_dump.")
    command: str = Field(description="Kernel debugger command to execute (e.g. '!process 0 0', 'vertarget', '!analyze -v').")
    timeout_seconds: Optional[int] = Field(default=None, description="Override the command timeout (seconds).")


class OpenCoreDump(BaseModel):
    """Parameters for opening a Linux core dump (gdb)."""
    core_path: str = Field(description="Path to the Linux core file (from the kernel, systemd-coredump after `coredumpctl dump -o`, or gcore).")
    executable_path: Optional[str] = Field(default=None, description="The program that crashed. Found automatically when it sits next to the core.")
    sysroot: Optional[str] = Field(default=None, description="A directory holding copies of the crashed machine's libraries at their original paths (lib/x86_64-linux-gnu/libc.so.6, ...). A `sysroot` folder next to the core is used automatically. Needed when this machine's libraries differ from the crashed one's.")
    solib_search_path: Optional[str] = Field(default=None, description="Extra directories (colon-separated) to look for shared libraries in, e.g. your own plugins.")
    timeout_seconds: Optional[int] = Field(default=None, description="Override the timeout (seconds) for opening and analyzing this core.")


class RunGdbCommand(BaseModel):
    """Parameters for running a command on a Linux core (gdb) session."""
    session_id: str = Field(description="A gdb session_id returned by open_core_dump.")
    command: str = Field(description="gdb command to execute (e.g. 'bt', 'thread apply all bt', 'info registers', 'x/16gx $sp', 'disassemble').")
    timeout_seconds: Optional[int] = Field(default=None, description="Override the command timeout (seconds).")


class CloseGdbSession(BaseModel):
    """Parameters for closing a Linux core (gdb) session."""
    session_id: str = Field(description="The gdb session_id to close.")


class OpenVmcore(BaseModel):
    """Parameters for opening a Linux kernel crash dump (drgn)."""
    vmcore_path: str = Field(description="Path to the kernel dump (a kdump vmcore, makedumpfile output, or a QEMU/libvirt guest memory dump in ELF format).")
    vmlinux_path: Optional[str] = Field(default=None, description="The kernel image with debug info (vmlinux). Found automatically when a vmlinux* file sits next to the dump; otherwise the usual debug-info locations are searched.")
    module_paths: Optional[List[str]] = Field(default=None, description="Kernel module files (.ko). By default every .ko next to the dump: the ones with debug info count as yours, the others as another vendor's.")


class RunDrgnCommand(BaseModel):
    """Parameters for running drgn Python against a kernel dump session."""
    session_id: str = Field(description="A session_id returned by open_vmcore.")
    code: str = Field(description="drgn Python run against the dump, with `prog` and the drgn helpers imported (for_each_task, stack_trace, slab_object_info, mutex_owner, ...). An expression's value is printed; `dmesg()` returns the kernel log's last 80 lines (`dmesg(0)`: all). Output over 20,000 characters is cut in the middle. Example: `prog.stack_trace(find_task(prog, 86))`.")


class CloseVmcoreSession(BaseModel):
    """Parameters for closing a kernel dump session."""
    session_id: str = Field(description="The session_id from open_vmcore to close.")


class TriageThreads(BaseModel):
    """Parameters for summarizing every thread of a session."""
    session_id: str = Field(description="A session_id from open_cdb_dump, open_cdb_remote, open_kd_dump or open_core_dump.")
    timeout_seconds: Optional[int] = Field(default=None, description="Override the timeout (seconds) for each debugger command the triage runs.")


class StoryStep(BaseModel):
    """One step of the AI's own account of what happened, drawn on the crash map."""
    text: str = Field(description="One or two sentences: what happened at this step, naming the source line to check.")
    threads: List[int] = Field(default_factory=list, description="Thread indexes (as triage_threads numbers them) this step is about.")
    functions: List[str] = Field(default_factory=list, description="Functions on those threads' stacks this step is about, module!function or function.")
    objects: List[str] = Field(default_factory=list, description="Variables or locks this step is about, as the triage names them (e.g. app!g_config).")
    source: Optional[str] = Field(default=None, description="file:line to show next to the step.")
    title: Optional[str] = Field(default=None, description="A short heading, e.g. 'Likely order, 2 of 4'.")


class DrawCrashMap(BaseModel):
    """Parameters for drawing a user-mode session as a crash map page."""
    session_id: str = Field(description="A session_id from open_cdb_dump or open_cdb_remote.")
    output_path: Optional[str] = Field(default=None, description="Where to write the .html page. Default: crash-map-<session>.html next to the dump, or in the temp folder.")
    source_dirs: List[str] = Field(default_factory=list, description="Folders to look in for source files the PDB names, when the paths it records do not exist on this machine (for example a build server's D:\\a\\... paths). Files are matched by name and by trailing path.")
    story: List[StoryStep] = Field(default_factory=list, description="Your own account of what happened, in order, once you have checked the triage against the code. Each step is drawn as AI reasoning, after the steps the triage reads from the dump and the code.")
    timeout_seconds: Optional[int] = Field(default=None, description="Override the timeout (seconds) for each debugger command, if the triage has to run.")


class OpenViewer(BaseModel):
    """Parameters for showing a session in the dump viewer."""
    session_id: str = Field(description="A session_id from open_cdb_dump, open_kd_dump, open_core_dump or open_vmcore.")
    source_dirs: List[str] = Field(default_factory=list, description="Folders with the source, when the paths the symbols record do not exist on this machine.")
    open_browser: bool = Field(default=True, description="Open the page in the user's browser. Set false to only return its address.")


class ViewerShow(BaseModel):
    """Parameters for moving the viewer to something."""
    session_id: str = Field(description="A session shown with open_viewer.")
    view: Literal["overview", "thread", "memory", "report", "modules", "console", "note"] = Field(description="What to show.")
    thread: Optional[str] = Field(default=None, description="view=thread: the thread as the viewer names it: the thread number for cdb and gdb (as in ~ and info threads), the pid for a vmcore, 'fault' or a thread address for a Windows kernel dump.")
    frame: Optional[int] = Field(default=None, description="view=thread: the frame number to select (as in kn or bt). Its variables, source, registers and disassembly open.")
    function: Optional[str] = Field(default=None, description="view=thread: select the first frame in this function instead of a frame number.")
    address: Optional[str] = Field(default=None, description="view=memory: a hex address.")
    length: Optional[int] = Field(default=None, description="view=memory: bytes to show (16 to 4096, default 256).")
    report: Optional[str] = Field(default=None, description="view=report: a report id, e.g. analyze, locks, heap, running, processes, log, blocked. viewer_state lists them.")
    note: Optional[int] = Field(default=None, description="view=note: a finding number from viewer_note, to scroll to.")
    message: Optional[str] = Field(default=None, description="A short line shown to the user as you move the view, e.g. 'This is the thread that freed the block'.")


class ViewerNote(BaseModel):
    """Parameters for a finding shown in the viewer."""
    session_id: str = Field(description="A session shown with open_viewer.")
    title: str = Field(description="The claim in one line.")
    text: str = Field(default="", description="What shows it: the values, the frame, the instruction. Addresses in it become links to the memory view.")
    evidence: Literal["dump", "code", "inferred"] = Field(description="dump: read directly from the dump (a value, a stack, a register). code: read from the source or disassembly. inferred: your reasoning, which the user should check.")
    thread: Optional[str] = Field(default=None, description="The thread that shows it, as viewer_show names threads.")
    frame: Optional[int] = Field(default=None, description="The frame in that thread.")
    address: Optional[str] = Field(default=None, description="An address that shows it.")
    report: Optional[str] = Field(default=None, description="A report id that shows it.")
    source: Optional[str] = Field(default=None, description="file:line it rests on, when there is one.")


class ViewerState(BaseModel):
    """Parameters for reading what the user is looking at."""
    session_id: str = Field(description="A session shown with open_viewer.")


class CloseCdbSession(BaseModel):
    """Parameters for closing a user-mode (cdb) session."""
    session_id: str = Field(description="The cdb session_id to close.")
    resume: Optional[bool] = Field(default=None, description="For a remote session, whether to let a stopped target run again on close. By default the target is left as the client found it: resumed if it was running when the client attached, stopped otherwise. Closing never stops a running target; ignored for a dump.")


class CloseKdSession(BaseModel):
    """Parameters for closing a kernel (kd) session."""
    session_id: str = Field(description="The kd session_id to close.")
    resume: bool = Field(default=True, description="Resume the target machine on close (send 'g' so it runs again); ignored for a dump. Set false to intentionally leave it halted at the break - note that freezes the whole machine until a debugger resumes it.")


class SendCtrlBreak(BaseModel):
    """Parameters for breaking into a running session."""
    session_id: str = Field(description="A live session_id (cdb remote or kd) to break into.")


class WaitForBreak(BaseModel):
    """Parameters for waiting until a resumed target stops."""
    session_id: str = Field(description="A live session_id (cdb remote or kd) whose target is running.")
    timeout_seconds: Optional[int] = Field(default=None, description=f"Maximum seconds to wait (default {WAIT_FOR_BREAK_TIMEOUT}). The target stops on a crash/bugcheck, a breakpoint, or a CTRL+BREAK from elsewhere.")


class ReadDebuggerLog(BaseModel):
    """Parameters for reading a session's debugger log."""
    session_id: str = Field(description="The session_id whose log to read. A closed session's log stays readable.")
    lines: int = Field(default=200, ge=1, le=2000, description="How many of the newest matching lines to return.")
    grep: Optional[str] = Field(default=None, description="Only return lines containing this text (case-insensitive).")


# Tools that drive cdb.exe / kd.exe, which exist only on Windows. On other hosts they cannot
# run, and listing them only costs the model tokens on every request.
WINDOWS_ONLY_TOOLS = {
    "list_dumps", "open_cdb_dump", "open_cdb_remote", "open_kd_session", "open_kd_dump",
    "run_cdb_command", "run_kd_command", "close_cdb_session", "close_kd_session",
    "send_ctrl_break", "wait_for_break", "read_debugger_log",
}


def _tool_visible(name: str) -> bool:
    import os
    import sys
    if sys.platform == "win32" or os.environ.get("MCP_WINDBG_ALL_TOOLS"):
        return True
    return name not in WINDOWS_ONLY_TOOLS


async def on_list_tools(ctx, params) -> ListToolsResult:
    result = _all_tools()
    return ListToolsResult(tools=[t for t in result if _tool_visible(t.name)])


def _all_tools():
    return ([
        Tool(
            name="list_dumps",
            description="""
            List Windows crash dump files in a directory.
            Helps discover dumps to analyze with open_cdb_dump (or open_kd_dump for kernel dumps).
            """,
            inputSchema=ListDumps.model_json_schema(),
        ),
        Tool(
            name="open_cdb_dump",
            description="""
            Open and triage a Windows crash dump with cdb.exe (user mode).
            Runs .lastevent and !analyze -v (optionally kb/lm/~) and returns a session_id.
            Use that session_id with run_cdb_command and close_cdb_session.
            For a kernel dump from a bugcheck (MEMORY.DMP, Minidump\\*.dmp) use open_kd_dump.
            """,
            inputSchema=OpenCdbDump.model_json_schema(),
        ),
        Tool(
            name="open_cdb_remote",
            description="""
            Attach to a user-mode remote debug server (-remote) with cdb.exe, e.g. one started
            with 'cdb -server tcp:port=5005 -noio <program>'. A target that is running when the
            client attaches is left running and the open returns without triage, unless break_in
            is true, which breaks in for the triage and leaves it stopped. The triage trims the
            !peb environment-variable block, which alone can dwarf the rest of the output; pass
            include_environment: true to keep it, or run !peb via run_cdb_command. Returns a
            session_id for run_cdb_command
            / send_ctrl_break / close_cdb_session. For kernel targets use open_kd_session instead.
            WARNING: CDB 10.0.29661.1004 in -server mode with NUL stdin (/dev/null, subprocess.DEVNULL), or a
            stdin pipe at EOF, can exhaust Windows nonpaged pool and freeze the host. For
            unattended startup put -server and its transport first, then -noio. This disables
            local console I/O; use the remote client for commands and output. Apply -noio only
            to the external -server process, never to the MCP-managed -remote client. Never use NUL/EOF
            stdin without -noio. Arrange cleanup before launching; record the spawned server PID.
            close_cdb_session closes only the MCP client, not the external server. Stop only
            servers you started; leave pre-existing servers alone. If 'Could not write to pipe,
            1450' repeats, stop your owned server instead of retrying. Details:
            https://github.com/microsoft/WinDbg-Feedback/issues/402
            """,
            inputSchema=OpenCdbRemote.model_json_schema(),
        ),
        Tool(
            name="open_kd_session",
            description="""
            Attach to a kernel target with kd.exe (-k). Waits for the target to connect, breaks in,
            and returns a session_id for run_kd_command / send_ctrl_break / close_kd_session.
            Connection strings: KDNET 'net:port=50000,key=1.2.3.4', named pipe
            'com:pipe,port=\\\\.\\pipe\\com_1,baud=115200,reconnect,resets=0', or serial 'com:port=COM1,baud=115200'.
            """,
            inputSchema=OpenKdSession.model_json_schema(),
        ),
        Tool(
            name="open_kd_dump",
            description="""
            Open and triage a kernel-mode crash dump with kd.exe: a complete, kernel, or bitmap
            memory dump (MEMORY.DMP) or a small memory dump (Minidump\\*.dmp) written by a bugcheck.
            Runs vertarget and !analyze -v (optionally kb/lm/~) and returns a session_id
            for run_kd_command and close_kd_session. For user-mode dumps use open_cdb_dump.
            """,
            inputSchema=OpenKdDump.model_json_schema(),
        ),
        Tool(
            name="run_cdb_command",
            description="""
            Run a WinDbg/CDB command on a user-mode session (from open_cdb_dump or open_cdb_remote),
            addressed by session_id. Optional timeout_seconds overrides the default.
            """,
            inputSchema=RunCdbCommand.model_json_schema(),
        ),
        Tool(
            name="run_kd_command",
            description="""
            Run a command on a kernel session (from open_kd_session or open_kd_dump), addressed by session_id.
            Optional timeout_seconds overrides the default (kernel memory reads can be slow).
            """,
            inputSchema=RunKdCommand.model_json_schema(),
        ),
        Tool(
            name="triage_threads",
            description="""
            Find the likely cause of a crash or hang. Works on a user-mode session (open_cdb_dump,
            open_cdb_remote) and on a kernel dump (open_kd_dump): for a blue screen it reads past the
            module !analyze blames to what led there (a pool overrun found by a later free, a spin
            lock held across a pageable call, a pointer your driver passed another driver after
            releasing it, a flipped bit in loaded code, an ERESOURCE cycle in an NMI hang dump).
            Run it right after opening any dump, crash or hang, before reading
            code by hand: besides the stacks it reads your code for what led to the failure, which
            !analyze and the crashing stack do not show (another thread that nulled the pointer a
            crash read, the copy that overran a heap block, a cycle of threads waiting on locks and
            events, a lock taken and never released, a thread pool whose workers all wait inside a
            task), and opens with that cause and the source lines to check it against.
            It also summarizes every thread in one short report, instead of reading ~*k. Shows the faulting thread's stack at the
            exception first, collapses threads with identical stacks into one entry with a count,
            classifies each group (idle thread pool, sleeping, waiting on a critical section or
            SRW lock, running in your code), joins critical section owners from !locks to the
            threads waiting for them, reports ownership cycles as deadlocks, and suggests next
            commands. Frames in non-Windows modules are marked as your code, with source file and
            line, and the faulting and most suspicious threads include the parameters and locals of
            those frames. Use it first on any dump: it is one pass over what a first analysis
            needs, so follow-up commands are only needed for what depends on a hypothesis. SRW lock owners are not recorded by Windows and
            are never guessed; lock analysis needs ntdll symbols (the Microsoft symbol server).
            On a running remote target the first command breaks in, as with run_cdb_command.
            """,
            inputSchema=TriageThreads.model_json_schema(),
        ),
        Tool(
            name="draw_crash_map",
            description="""
            Draw a user-mode session (open_cdb_dump, open_cdb_remote) as one offline HTML page for a
            person to look at: each group of threads is a column of its stack frames, the variables
            and locks the triage followed sit above them, and lines join each frame to what it
            reads, writes, holds or waits for. A step-by-step story walks through the evidence,
            and every step says whether it was read from the dump, read from the code, or inferred
            (the likely order of events, to check against the source). Pass `story` to add your
            own account of what happened, drawn as AI reasoning. Source lines are shown next to
            each step when the source files are on this machine (pass source_dirs when the PDB's
            paths are from another machine). Returns the page's path; tell the user to open it.
            Uses the result of the last triage_threads on the session, or runs it.
            """,
            inputSchema=DrawCrashMap.model_json_schema(),
        ),
        Tool(
            name="open_core_dump",
            description="""
            Open a Linux core dump with gdb and analyze it. The result already contains the
            triage: the most likely cause with the source lines to check (a deadlock or a lock
            whose owner is gone, a signal handler that took a lock, a heap block overwritten
            before it was freed and the text that overran it, a dangling pointer handed to
            another library and the code that freed it, a call into an unloaded library, a
            flipped bit in loaded code, a busy wait), then the stacks, grouped. Your modules are
            the ones with debug info; libraries without it count as another vendor's. Keep the
            returned session_id for run_gdb_command. Needs gdb on the machine running the server
            (on Windows, run the server in WSL).
            """,
            inputSchema=OpenCoreDump.model_json_schema(),
        ),
        Tool(
            name="run_gdb_command",
            description="""
            Run a gdb command on a Linux core session from open_core_dump and return its output.
            """,
            inputSchema=RunGdbCommand.model_json_schema(),
        ),
        Tool(
            name="close_gdb_session",
            description="""
            Close a Linux core (gdb) session and release its gdb process.
            """,
            inputSchema=CloseGdbSession.model_json_schema(),
        ),
        Tool(
            name="open_vmcore",
            description="""
            Open a Linux kernel crash dump (vmcore) with drgn and analyze it. The result already
            contains the triage: the most likely cause with the source lines to check (a spin
            lock or mutex deadlock and the lock order, a mutex whose owner exited and the path
            that returns without unlocking, a slab object overrun and the text that overran it,
            a dangling pointer and the code that freed or cleared it, a function pointer into
            an unloaded module and the module that never unregistered it, a call whose offset
            changed in loaded code and the code that wrote it), then the stacks. Modules (.ko)
            next to the dump with debug info are yours; the others are another vendor's. Keep
            the returned session_id for run_drgn_command.
            """,
            inputSchema=OpenVmcore.model_json_schema(),
        ),
        Tool(
            name="run_drgn_command",
            description="""
            Run drgn Python against a kernel dump session from open_vmcore and return what it
            prints.
            """,
            inputSchema=RunDrgnCommand.model_json_schema(),
        ),
        Tool(
            name="close_vmcore_session",
            description="""
            Close a kernel dump (drgn) session.
            """,
            inputSchema=CloseVmcoreSession.model_json_schema(),
        ),
        Tool(
            name="close_cdb_session",
            description="""
            Close a user-mode (cdb) session and release its resources, addressed by session_id.
            For a remote session this closes only the MCP client, not the external debug server.
            Stop any server you started separately; leave pre-existing servers alone. The target
            is left as the client found it (resumed if it was running at attach, stopped otherwise)
            unless resume says otherwise.
            """,
            inputSchema=CloseCdbSession.model_json_schema(),
        ),
        Tool(
            name="close_kd_session",
            description="""
            Close a kernel (kd) session and release its resources, addressed by session_id.
            """,
            inputSchema=CloseKdSession.model_json_schema(),
        ),
        Tool(
            name="send_ctrl_break",
            description="""
            Break into a running live session (cdb remote or kd), addressed by session_id.
            Useful to interrupt a running target so commands work again.
            """,
            inputSchema=SendCtrlBreak.model_json_schema(),
        ),
        Tool(
            name="wait_for_break",
            description="""
            Block until a resumed target stops, and return everything it printed when it did.
            Use this after letting the target run with 'g' - to catch the bugcheck, the
            breakpoint report, or the break-in banner. Returns immediately if the target is
            already stopped. If it is still running when the wait expires, the target is left
            running: wait again, or halt it with send_ctrl_break.
            """,
            inputSchema=WaitForBreak.model_json_schema(),
        ),
        Tool(
            name="read_debugger_log",
            description="""
            Read the newest lines a session's debugger printed, including output no tool call
            returned, such as kernel debug prints while the target ran. Optionally keep only
            lines containing grep. Needs the server started with --log-dir; works after the
            session is closed.
            """,
            inputSchema=ReadDebuggerLog.model_json_schema(),
        ),
        Tool(
            name="open_viewer",
            description="""
            Show an open dump session to the user in the dump viewer: a local browser page with the
            crash map, every thread's stack (variables, source, registers, disassembly), memory,
            reports such as !analyze -v, modules and a console. The page and your tools share one
            debugger: every command you run on this session afterwards also appears on the page,
            so the user can check each result. Drive the page with viewer_show, put your findings on
            it with viewer_note, and read what the user is looking at with viewer_state. Note that
            the user's clicks can change the debugger's current thread and frame: name the thread
            in your commands (~3k, thread 3) instead of relying on the current one. Returns the
            page's address. Call it once per session; calling again returns the same page.
            """,
            inputSchema=OpenViewer.model_json_schema(),
        ),
        Tool(
            name="viewer_show",
            description="""
            Move the user's viewer to what you are talking about: a thread and frame, a memory
            address, a report, the overview, or one of your findings. Use it as you explain, so
            the user sees the evidence on screen. Needs open_viewer first.
            """,
            inputSchema=ViewerShow.model_json_schema(),
        ),
        Tool(
            name="viewer_note",
            description="""
            Put one finding on the user's viewer, with the evidence it rests on and links to the
            thread, frame, address or report that shows it. Mark honestly what was read from the
            dump, read from the code, or inferred: inferred findings are the ones the user checks.
            Returns the finding's number. Needs open_viewer first.
            """,
            inputSchema=ViewerNote.model_json_schema(),
        ),
        Tool(
            name="viewer_state",
            description="""
            What the user is looking at in the viewer right now: the view, thread, frame, function,
            source line, memory address, report, text they selected, and the last command they
            typed. Call it when the user says "this", "here" or "that frame". Also lists the
            reports the page offers. Needs open_viewer first.
            """,
            inputSchema=ViewerState.model_json_schema(),
        ),
    ])

# One entry per <name>.prompt.md in prompts/. Each takes a single optional
# argument; when the caller supplies it, it is pinned to the top of the prompt
# text so the model starts with the target instead of asking for it.
PROMPT_SPECS = {
    "dump-triage": {
        "title": "Crash Dump Triage Analysis",
        "description": "Comprehensive single crash dump analysis with detailed metadata extraction and structured reporting",
        "argument": "dump_path",
        "argument_description": "Path to the Windows crash dump file to analyze (optional - will prompt if not provided)",
        "label": "Dump file to analyze",
    },
    "investigate": {
        "title": "Investigate in the Viewer",
        "description": "Open a dump (Windows or Linux, user or kernel) in the dump viewer and investigate it with the user, showing the evidence for every finding on screen",
        "argument": "dump_path",
        "argument_description": "Path to the crash dump (optional - will prompt if not provided)",
        "label": "Dump file to investigate",
    },
    "remote-triage": {
        "title": "Live Target Investigation",
        "description": "Investigate a live user-mode target through a cdb debugging server: break in, orient, and track down a hang or crash",
        "argument": "connection_string",
        "argument_description": "The -remote connection string, e.g. tcp:Port=5005,Server=192.168.0.100 (optional - will prompt if not provided)",
        "label": "Target to connect to",
    },
    "kernel-triage": {
        "title": "Kernel Target Investigation",
        "description": "Investigate a live kernel target over a -k connection: orient, track down a bugcheck or hang, and release the machine",
        "argument": "connection_string",
        "argument_description": "The -k connection string, e.g. net:port=50000,key=1.2.3.4 (optional - will prompt if not provided)",
        "label": "Kernel target to connect to",
    },
}

async def on_list_prompts(ctx, params) -> ListPromptsResult:
    return ListPromptsResult(prompts=[
        Prompt(
            name=name,
            title=spec["title"],
            description=spec["description"],
            arguments=[
                PromptArgument(
                    name=spec["argument"],
                    description=spec["argument_description"],
                    required=False,
                ),
            ],
        )
        for name, spec in PROMPT_SPECS.items()
    ])

async def on_get_prompt(ctx, params) -> GetPromptResult:
    name, arguments = params.name, params.arguments or {}

    spec = PROMPT_SPECS.get(name)
    if spec is None:
        raise MCPError(INVALID_PARAMS, f"Unknown prompt: {name}")

    try:
        prompt_content = load_prompt(name)
    except FileNotFoundError as e:
        raise MCPError(INTERNAL_ERROR, f"Prompt file not found: {e}")

    target = arguments.get(spec["argument"], "")
    if target:
        prompt_text = f"**{spec['label']}:** {target}\n\n{prompt_content}"
    else:
        prompt_text = prompt_content

    return GetPromptResult(
        description=spec["description"],
        messages=[
            PromptMessage(
                role="user",
                content=TextContent(
                    type="text",
                    text=prompt_text
                ),
            ),
        ],
    )
