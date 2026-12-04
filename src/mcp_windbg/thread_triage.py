"""Summarize every thread of a user-mode target before the model reads them.

A real service or game dump holds hundreds of threads, and most of them are
idle thread pool workers or pollers parked in a wait. ``~*k`` on such a process
runs past the 2000-line retention cap, and when it fits the model spends its
context on identical idle stacks. ``triage_threads`` does the sorting on the
server instead:

- the event thread first, with the exception context's stack when there is one;
- threads with identical stacks collapsed into one entry with a count;
- each group classified by what its top frames are waiting in;
- critical section owners (from ``!locks``) joined to the threads waiting to
  enter them, and ownership cycles reported as deadlocks;
- file and line for every frame in your code, so an assistant that has the
  source can open the exact line;
- parameters and locals of your frames on the faulting thread and on the few
  threads ranked most suspicious, and the version of each of your modules;
- a short list of next commands.

A dump is one moment, so most of what an analysis needs can be read in one
pass. This is that pass: the model gets one compact report and only has to ask
the debugger for what depends on its hypothesis, such as following a pointer.

Everything is read with ordinary debugger commands through the session, so the
analysis works on dumps and on a stopped remote target alike, and leaves the
session's current thread and scope as it found them.

The parsing is split from the collection so it can be tested on captured text
without ``cdb.exe``: :func:`collect` talks to the debugger and returns a
:class:`TriageInput` of raw output, :func:`analyze` turns that into a
:class:`Triage`, and :func:`render` formats it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import code_refs

#: Frames read per thread. Deep enough to reach the thread's entry point on
#: almost every stack, short enough that a batch of threads stays far below the
#: session's retained-output cap.
STACK_DEPTH = 48

#: Threads read per debugger command. Each thread costs at most
#: STACK_DEPTH + 3 lines, so a batch stays well inside MAX_RETAINED_LINES.
BATCH_SIZE = 30

#: Groups listed in full before the rest are summarized in one line each.
MAX_DETAILED_GROUPS = 12

#: Groups below this score, with no lock facts, are listed in one line each.
MIN_DETAILED_SCORE = 30

#: Frames shown for a group's representative stack.
MAX_SHOWN_FRAMES = 14

#: Threads (besides the faulting one) whose frames get their variables read,
#: and how many of your frames per thread.
MAX_VARIABLE_THREADS = 3
MAX_VARIABLE_FRAMES = 3

#: Variables and characters shown per frame, so one huge struct or string
#: cannot crowd out the rest of the report.
MAX_VARIABLES_PER_FRAME = 12
MAX_VALUE_CHARS = 160

#: Your modules named in the report header.
MAX_LISTED_MODULES = 12

#: Your modules whose version and build time are listed.
MAX_MODULE_DETAILS = 5

_BATCH_MARKER = "@@triage_thread"
_FRAME_MARKER = "@@triage_frame"
_MODULE_MARKER = "@@triage_module"
_LOCK_MARKER = "@@triage_lock"
_CXX_MARKER = "@@triage_cxx"

#: Magic value in the first parameter of an MSVC C++ exception record (e06d7363).
_CXX_MAGIC = "19930520"
_CXX_CODE = "e06d7363"
#: Hits of the C++ exception magic searched for on the faulting stack.
MAX_CXX_CANDIDATES = 4

_PROMPT = re.compile(r"^\s*\d+:\d+(?::[a-z0-9]+)?>\s?", re.IGNORECASE)
_THREAD_LINE = re.compile(
    r"^\s*([.#])?\s*(\d+)\s+Id:\s*([0-9a-f]+)\.([0-9a-f]+)\s+Suspend:\s*(-?\d+)\s+Teb:\s*\S+\s+(\w+)(.*)$",
    re.IGNORECASE,
)
_LAST_EVENT = re.compile(
    r"Last event:\s*([0-9a-f]+)\.([0-9a-f]+):\s*(.*?)\s*(?:-\s*code\s+([0-9a-f]+))?\s*(?:\(.*\))?\s*$",
    re.IGNORECASE,
)
_CRITSEC = re.compile(r"^CritSec\s+(\S+)\s+at\s+([0-9a-f`]+)", re.IGNORECASE)
_FIELD = re.compile(r"^(\w+)\s+(-?\S+)")
_MODULE_LINE = re.compile(r"^[0-9a-f`]+\s+[0-9a-f`]+\s+(\S+)\s+(?:\(.*?\)\s+)?(.*)$", re.IGNORECASE)
_RUNAWAY_LINE = re.compile(r"^\s*(\d+):([0-9a-f]+)\s+(\d+)\s+days\s+(\d+):(\d+):(\d+(?:\.\d+)?)", re.IGNORECASE)
_HEX_ARG = re.compile(r"\b([0-9a-f]{8}`?[0-9a-f]{8})\b", re.IGNORECASE)
_OFFSET = re.compile(r"\+0x[0-9a-f]+$", re.IGNORECASE)
#: One `kn` line: frame number, Child-SP and RetAddr (or the inline marker), call site.
_KN_LINE = re.compile(
    r"^\s*([0-9a-f]{2,})\s+(?:\(Inline Function\)\s+\S+|[0-9a-f`]+\s+[0-9a-f`]+)\s+(.+)$",
    re.IGNORECASE,
)
_SOURCE = re.compile(r"\s+\[(.+?) @ (\d+)\]\s*$")
#: Location column `dv /v` prints before a variable: an address or a register.
_DV_LOCATION = re.compile(r"^(?:[0-9a-f]{8}`?[0-9a-f]{8}|[0-9a-f]{8}|@\w+)\s+", re.IGNORECASE)
#: `dv` prints this in front of a variable whose value is gone (optimized away).
_DV_UNAVAILABLE = re.compile(r"^<unavailable>\s+", re.IGNORECASE)
_EXR_FIELD = re.compile(r"^\s*(ExceptionAddress|ExceptionCode|NumberParameters|Parameter\[(\d+)\]):\s*(\S+)(.*)$", re.IGNORECASE)
_EXR_ACCESS = re.compile(r"Attempt(?:ed)? to (read|write|execute)\b.*?address\s+([0-9a-f`]+)", re.IGNORECASE)
_EXR_SUBCODE = re.compile(r"Subcode:\s*(0x[0-9a-f]+)\s*(\S*)", re.IGNORECASE)
_LN_EXACT = re.compile(r"Exact matches:\s*$", re.IGNORECASE)
_LN_LINE = re.compile(r"^\(([0-9a-f`]+)\)\s+(\S+)", re.IGNORECASE)

#: Lines the debugger interleaves with command output that are not frames.
_NOISE = (
    "***",
    "WARNING",
    "ERROR",
    "Unable to ",
    "Couldn't ",
    "Call Site",
    "Child-SP",
    "Resetting default scope",
    "Frame IP not in any known module",
    "Following frames may be wrong",
    "Symbol search path",
    "^",
)
_PERF_SUFFIX = re.compile(r"\s+<PERF>\s+\(.*\)$")

#: Module names (lower case, without extension) that are part of the C/C++
#: runtime even when an application ships them next to its executable.
_RUNTIME_PREFIXES = ("msvcp", "vcruntime", "ucrtbase", "concrt", "vccorlib", "vcomp", "msvcr")


# --- Collected input -----------------------------------------------------------

@dataclass
class TriageInput:
    """Raw debugger output, as :func:`collect` gathered it."""
    threads: List[str]
    last_event: List[str]
    stacks: List[str]
    exception_stack: List[str] = field(default_factory=list)
    locks: List[str] = field(default_factory=list)
    modules: List[str] = field(default_factory=list)
    runaway: List[str] = field(default_factory=list)
    lock_waits: Dict[int, List[str]] = field(default_factory=dict)
    #: `dv` output per frame: key "exception" or a thread index, then frame number.
    variables: Dict[str, Dict[int, List[str]]] = field(default_factory=dict)
    #: `lmvm` output per module name.
    module_details: Dict[str, List[str]] = field(default_factory=dict)
    #: `.exr -1`: the exception record behind the last event.
    exception_record: List[str] = field(default_factory=list)
    #: `ln` on each critical section address read from a waiter's stack, used
    #: when `!locks` could not list the held sections.
    lock_names: Dict[str, List[str]] = field(default_factory=dict)
    #: The thrown C++ object's type names and `what()` text, when the crash is
    #: an unhandled C++ exception.
    cxx: Dict[str, List[str]] = field(default_factory=dict)
    #: Pointer size of the target in bytes, from `.effmach`.
    pointer_size: int = 8
    #: Output of each command the code-reference pass sent, by command.
    refs: Dict[str, List[str]] = field(default_factory=dict)


#: Last events that only record how the dump was taken, not a failure:
#: a break-in (a tool, a watchdog, or the process dumping itself) and the
#: wake that a non-invasive attach (`cdb -pv`) reports.
_SNAPSHOT_CODES = ("80000003", "80000007")

#: A breakpoint in one of these is the debugger's own break (process start or
#: a break-in), not code that hit `__debugbreak()`.
_BREAK_IN_FUNCTIONS = ("ldrpdodebuggerbreak", "dbgbreakpoint", "dbguiremotebreakin")

#: Fail-fast subcodes worth explaining (the rest are shown as cdb names them).
_FAST_FAIL = {
    "0x2": "a stack buffer overrun (/GS cookie check failed)",
    "0x7": "abort() or std::terminate (FATAL_APP_EXIT), not a buffer overrun",
    "0x5": "an invalid argument to a CRT function",
    "0xa": "an invalid set of context, the stack was corrupt when an exception was raised",
}

#: Exception codes the debugger leaves without a name.
_CODE_NAMES = {
    "c0000374": "Heap corruption",
    "c0000409": "Fail fast (__fastfail)",
    "e06d7363": "C++ exception",
}


@dataclass
class ExceptionRecord:
    code: Optional[str] = None
    address: Optional[str] = None
    parameters: List[str] = field(default_factory=list)
    access: Optional[str] = None           # read / write / execute
    access_address: Optional[str] = None
    subcode: Optional[str] = None
    subcode_name: str = ""


# --- Analysis result -------------------------------------------------------------

@dataclass
class Frame:
    number: int
    name: str                      # module!function, no offset or source
    source: Optional[str] = None   # "file:line" when line information exists
    site: str = ""                 # as `kn` prints it, with the offset


@dataclass
class ThreadInfo:
    index: int
    pid: str
    tid: str
    frozen: bool = False
    name: str = ""
    current: bool = False
    frames: List[str] = field(default_factory=list)
    detail: List[Frame] = field(default_factory=list)
    user_ms: Optional[float] = None


@dataclass
class CriticalSection:
    name: str
    address: str
    owner_tid: Optional[str]
    lock_count: Optional[int] = None


@dataclass
class Group:
    state: str
    label: str
    score: int
    threads: List[ThreadInfo]
    frames: List[str]
    notes: List[str] = field(default_factory=list)
    detail: List[Frame] = field(default_factory=list)
    variables: Dict[int, List[str]] = field(default_factory=dict)


@dataclass
class Triage:
    thread_count: int
    event_thread: Optional[ThreadInfo]
    event_description: str
    event_code: Optional[str]
    exception_frames: List[str]
    exception_detail: List[Frame]
    exception_variables: Dict[int, List[str]]
    groups: List[Group]
    critical_sections: List[CriticalSection]
    waits_for: Dict[int, CriticalSection]
    deadlocks: List[List[int]]
    user_modules: List[str]
    module_details: Dict[str, str]
    warnings: List[str]
    next_commands: List[str]
    #: Plain statements about the exception: what was accessed, fail-fast
    #: reason, C++ exception type and message.
    event_facts: List[str] = field(default_factory=list)
    #: Critical sections read from waiters' stacks when `!locks` had nothing:
    #: address -> (name, waiting thread indexes).
    unverified_locks: Dict[str, Tuple[str, List[int]]] = field(default_factory=dict)
    #: A limit so large it goes above everything else.
    headline: Optional[str] = None
    #: Modules of other products in the process (antivirus, overlays, hooks).
    third_party: List[str] = field(default_factory=list)
    #: Who else touches what the failure points at, read from the code.
    refs: Optional["code_refs.RefsResult"] = None
    #: The causes the evidence points to, one sentence each, naming the source
    #: lines to check them against. Shown first.
    findings: List[str] = field(default_factory=list)


# --- Collection ----------------------------------------------------------------

def collect(session, timeout: int, pointer_size: int = 8) -> TriageInput:
    """Run the debugger commands the triage needs and return their raw output.

    Stacks are read with thread-qualified commands (``~N kn``), and the
    exception context that ``.ecxr`` selects is reset with ``.cxr`` straight
    after. Line information is switched on for the stacks; :func:`triage_threads`
    switches it off again when the triage ends.
    """
    send = lambda command: session.send_command(command, timeout=timeout)  # noqa: E731

    send(".lines -e")
    threads = send("~")
    last_event = send(".lastevent")
    indexes = [t.index for t in parse_threads(threads)]

    stacks: List[str] = []
    for start in range(0, len(indexes), BATCH_SIZE):
        batch = indexes[start:start + BATCH_SIZE]
        command = "; ".join(f".echo {_BATCH_MARKER} {i}; ~{i} kn {STACK_DEPTH}" for i in batch)
        stacks.extend(send(command))

    exception_stack: List[str] = []
    exception_record: List[str] = []
    cxx: Dict[str, List[str]] = {}
    _, _, event_code = parse_last_event(last_event)
    if event_code != "80000007":
        if event_code and event_code not in _SNAPSHOT_CODES:
            exception_record = send(".exr -1")
        ecxr = send(".ecxr")
        if not any("exception context" in line.lower() for line in ecxr):
            exception_stack = send(f"kn {STACK_DEPTH}")
            send(".cxr")
    record = parse_exception_record(exception_record)
    if exception_record:
        if record.code == _CXX_CODE or any(
            _function(f.name) == "_cxxthrowexception" for f in parse_frames(exception_stack)
        ):
            cxx = _collect_cxx(send, record, pointer_size)

    locks = send("!locks")
    modules = send("lmf")
    runaway = send("!runaway 1")

    # A thread entering a critical section does not say which one in its stack.
    # The section's address is the first argument of the enter routine and is
    # usually still in its home slot, which `kv` prints. With `!locks` it is
    # only trusted when it matches a section reported as held; without it (a
    # minidump holds no lock list) it is named with `ln` and reported as read
    # from the waiter's stack.
    parsed = parse_stacks(stacks)
    waiting = [i for i, frames in parsed.items() if _is_critical_section_wait([f.name for f in frames])]
    lock_waits: Dict[int, List[str]] = {}
    for start in range(0, len(waiting), BATCH_SIZE):
        batch = waiting[start:start + BATCH_SIZE]
        command = "; ".join(f".echo {_BATCH_MARKER} {i}; ~{i} kv 8" for i in batch)
        lock_waits.update(_split_batches(send(command)))

    lock_names: Dict[str, List[str]] = {}
    sections, _ = parse_locks(locks)
    if lock_waits and not any(s.owner_tid for s in sections):
        addresses = sorted({a for a in (waited_section_address(v) for v in lock_waits.values()) if a})
        if addresses:
            command = "; ".join(f".echo {_LOCK_MARKER} {a}; ln {a}" for a in addresses)
            lock_names = _split_markers(send(command), _LOCK_MARKER)

    return TriageInput(
        threads=threads, last_event=last_event, stacks=stacks,
        exception_stack=exception_stack, locks=locks, modules=modules,
        runaway=runaway, lock_waits=lock_waits, exception_record=exception_record,
        lock_names=lock_names, cxx=cxx,
        pointer_size=pointer_size,
    )


def _collect_cxx(send, record: "ExceptionRecord", pointer_size: int) -> Dict[str, List[str]]:
    """Type names and message of the C++ object an unhandled exception threw.

    When the dump's exception is the C++ exception itself its parameters name
    the object. More often the process died in std::terminate, and the original
    record is still on the faulting stack above the fail-fast context: it is
    found by the MSVC magic value in its first parameter and checked by the
    exception code in front of it. The type names come from the throw info's
    catchable types (image-relative on 64-bit), which live in the image, so
    they read even from a small dump; the message lives on the heap and reads
    only from a full one.
    """
    p = pointer_size
    if record.code == _CXX_CODE and len(record.parameters) >= 3:
        obj, throw_info = record.parameters[1], record.parameters[2]
        base = record.parameters[3] if len(record.parameters) > 3 else "0"
    else:
        search = "q" if p == 8 else "d"
        hits = [
            line.strip().split()[0] for line in _clean(
                send(f".ecxr; s -[1]{search} @$csp L?0x4000 {_CXX_MAGIC}; .cxr")
            )
            if re.fullmatch(r"0x[0-9a-f`]+", line.strip().split()[0], re.IGNORECASE)
        ][:MAX_CXX_CANDIDATES]
        if not hits:
            return {}
        info = 4 * p if p == 8 else 0x14  # offset of ExceptionInformation[0]
        command = "; ".join(
            f".echo {_CXX_MARKER} {h}; .printf \"%x %p %p %p\\n\", "
            f"dwo({h}-0x{info:x}), poi({h}+0x{p:x}), poi({h}+0x{2 * p:x}), "
            + (f"poi({h}+0x{3 * p:x})" if p == 8 else "0")
            for h in hits
        )
        found = None
        for _, lines in _split_markers(send(command), _CXX_MARKER).items():
            fields = lines[0].split() if lines else []
            if len(fields) == 4 and fields[0].lower() == _CXX_CODE:
                found = fields[1:]
                break
        if found is None:
            return {}
        obj, throw_info, base = found
    if p == 8:
        array = f"({base}+dwo({throw_info}+0xc))"
        names = [f"({base}+dwo({base}+dwo({array}+0x{4 + 4 * i:x})+4)+0x10)" for i in range(4)]
        count = f"dwo({array})"
    else:
        array = f"dwo({throw_info}+0xc)"
        names = [f"(dwo(dwo({array}+0x{4 + 4 * i:x})+4)+8)" for i in range(4)]
        count = f"dwo({array})"
    parts = [f".echo {_CXX_MARKER} count; .printf \"%d\\n\", {count}"]
    for i, name in enumerate(names):
        parts.append(f".echo {_CXX_MARKER} type{i}; .if ({count} > {i}) {{ .printf \"%ma\\n\", {name} }}")
    parts.append(f".echo {_CXX_MARKER} what; .printf \"%ma\\n\", poi({obj}+0x{p:x})")
    out = _split_markers(send("; ".join(parts)), _CXX_MARKER)
    out["object"] = [obj]
    return out


def collect_details(session, timeout: int, data: TriageInput, triage: "Triage") -> None:
    """Read variables on the frames that matter and the version of your modules.

    Which frames matter depends on the ranking, so this runs after a first
    :func:`analyze`. Reading another thread's locals means making it current
    (``~Ns``); the thread that was current is made current again at the end.
    """
    send = lambda command: session.send_command(command, timeout=timeout)  # noqa: E731
    user_set = {name.lower() for name in triage.user_modules}

    def user_frames(detail: Sequence[Frame]) -> List[int]:
        return [f.number for f in detail if _module(f.name) in user_set][:MAX_VARIABLE_FRAMES]

    def frames_command(key: str, numbers: Sequence[int]) -> str:
        return "; ".join(
            f".echo {_FRAME_MARKER} {key} {n}; .frame 0n{n}; dv /t /v" for n in numbers
        )

    if triage.event_thread is not None and triage.exception_detail:
        numbers = user_frames(triage.exception_detail)
        if numbers:
            output = send(".ecxr; " + frames_command("exception", numbers) + "; .cxr")
            data.variables.update(_split_frames(output))

    chosen = [g for g in triage.groups if 40 <= g.score < 100][:MAX_VARIABLE_THREADS]
    parts = []
    for group in chosen:
        thread = group.threads[0]
        numbers = user_frames(thread.detail)
        if numbers:
            parts.append(f"~{thread.index}s; " + frames_command(str(thread.index), numbers))
    if parts:
        current = next((t.index for t in parse_threads(data.threads) if t.current), None)
        restore = f"; ~{current}s" if current is not None else ""
        data.variables.update(_split_frames(send("; ".join(parts) + restore)))

    names = triage.user_modules[:MAX_MODULE_DETAILS]
    if names:
        command = "; ".join(f".echo {_MODULE_MARKER} {name}; lmvm {name}" for name in names)
        data.module_details.update(_split_markers(send(command), _MODULE_MARKER))


def _run_refs(data: TriageInput, run) -> "code_refs.RefsResult":
    """The code-reference pass over what :func:`collect` read.

    ``run`` sends a command (while collecting) or looks its output up in
    ``data.refs`` (while analyzing); the pass is the same either way.
    """
    threads = parse_threads(data.threads)
    by_tid = {t.tid: t for t in threads}
    modules = parse_modules(data.modules)
    user_modules = [
        name for name, path in modules.items()
        if not _is_system_path(path) and not name.lower().startswith(_RUNTIME_PREFIXES)
    ]
    third = set(_third_party({n: modules[n] for n in user_modules}))
    user_modules = [n for n in user_modules if n not in third]
    user_set = {n.lower() for n in user_modules}

    def is_user(frame: str) -> bool:
        return _module(frame) in user_set

    stacks = parse_stacks(data.stacks)
    views = []
    for t in threads:
        frames = stacks.get(t.index, [])
        state = classify([f.name for f in frames], is_user)[0]
        views.append(code_refs.ThreadView(t.index, [f.site or f.name for f in frames], state))

    event_tid, _, event_code = parse_last_event(data.last_event)
    event = by_tid.get(event_tid) if event_tid else None
    event_index = event.index if event is not None and event_code not in _SNAPSHOT_CODES else None
    record = parse_exception_record(data.exception_record)
    fault_site = None
    exception = parse_frames(data.exception_stack)
    if event_index is not None and record.access in ("read", "write") and exception:
        fault_site = exception[0].site or None

    sections, _ = parse_locks(data.locks)
    held = {s.address: s for s in sections if s.owner_tid}
    waits_owner = {}
    for index, lines in data.lock_waits.items():
        section = parse_lock_wait(lines, held)
        if section is not None:
            owner = by_tid.get(section.owner_tid)
            waits_owner[index] = (section.address, owner.index if owner else None)

    return code_refs.run_pipeline(
        run, threads=views, user_modules=user_modules, module_lines=_clean(data.modules),
        fault_site=fault_site, event_index=event_index, waits_owner=waits_owner,
        heap_error=event_index is not None and (record.code or event_code) == "c0000374",
        pointer_size=data.pointer_size,
        exception_sites=[f.site or f.name for f in exception] if event_index is not None else [],
        third_party=sorted(third),
        null_fault=not record.access_address or _near_null(record.access_address),
        fault_address=int(record.access_address, 16) if fault_site and record.access_address else None,
        cpu_ms=parse_runaway(data.runaway),
        check_code=event_index is not None and (
            (record.code or event_code) in ("c000001d", "c0000096")
            or record.access == "execute" and bool(record.access_address)
            and not _near_null(record.access_address) and not _unloaded_at(record.access_address, data)),
    )


def collect_refs(session, timeout: int, data: TriageInput) -> None:
    """Follow what the failure points at through the code (see :mod:`code_refs`)."""
    def run(command: str) -> List[str]:
        if command not in data.refs:
            data.refs[command] = _clean(session.send_command(command, timeout=timeout))
        return data.refs[command]
    _run_refs(data, run)


# --- Parsing ----------------------------------------------------------------------

def _clean(lines: Iterable[str]) -> List[str]:
    """Drop the echoed prompt prefix and blank lines."""
    out = []
    for line in lines:
        line = _PROMPT.sub("", line.rstrip())
        if line.strip():
            out.append(line)
    return out


def parse_exception_record(lines: Sequence[str]) -> ExceptionRecord:
    """The fields of ``.exr -1`` the report uses."""
    record = ExceptionRecord()
    for line in _clean(lines):
        m = _EXR_FIELD.match(line)
        if m:
            key, index, value, _ = m.groups()
            key = key.lower()
            if key == "exceptioncode":
                record.code = value.lower()
            elif key == "exceptionaddress":
                record.address = value.lower()
            elif index is not None:
                record.parameters.append(value.lower())
            continue
        a = _EXR_ACCESS.search(line)
        if a:
            record.access, record.access_address = a.group(1).lower(), a.group(2).lower()
            continue
        sub = _EXR_SUBCODE.search(line)
        if sub:
            record.subcode, record.subcode_name = sub.group(1).lower(), sub.group(2)
    return record


def _near_null(address: str) -> bool:
    try:
        return int(address.replace("`", ""), 16) < 0x10000
    except ValueError:
        return False


def waited_section_address(lines: Sequence[str]) -> Optional[str]:
    """First argument of the critical section enter routine in ``kv`` output.

    The contended path keeps it in its home slot on x64; on x86 every argument
    is on the stack. A zero or tiny value is a stale slot and is ignored.
    """
    ordered = sorted(
        (line for line in _clean(lines) if "criticalsection" in line.lower()),
        key=lambda line: 0 if "contended" in line.lower() else 1,
    )
    for line in ordered:
        args = line.split(" : ")
        if len(args) < 3:
            continue
        first = args[1].split()
        if first and not _near_null(first[0]):
            return _norm_addr(first[0])
    return None


def parse_symbol_name(lines: Sequence[str]) -> Optional[str]:
    """The symbol ``ln`` names for an exact match, or the nearest one."""
    cleaned = _clean(lines)
    for line in cleaned:
        m = _LN_LINE.match(line.strip())
        if m:
            name = m.group(2)
            return name[:-2] if name.endswith("+0") or name.endswith("|") else name
    return None


def parse_threads(lines: Sequence[str]) -> List[ThreadInfo]:
    threads = []
    for line in _clean(lines):
        m = _THREAD_LINE.match(line)
        if not m:
            continue
        marker, index, pid, tid, _, frozen, rest = m.groups()
        name = rest.strip().strip('"') if rest else ""
        threads.append(ThreadInfo(
            index=int(index), pid=pid.lower(), tid=tid.lower(),
            frozen=frozen.lower() == "frozen", name=name, current=marker == ".",
        ))
    return threads


def parse_last_event(lines: Sequence[str]) -> Tuple[Optional[str], str, Optional[str]]:
    """Return (thread id, description, exception code) from ``.lastevent``."""
    for line in _clean(lines):
        m = _LAST_EVENT.search(line)
        if m:
            _, tid, description, code = m.groups()
            return tid.lower(), description.strip(), (code.lower() if code else None)
    return None, "", None


def _frame(line: str) -> Optional[Frame]:
    """One ``kn`` line as a :class:`Frame`, or None for anything else.

    A frame line is recognised by its frame number and stack columns, so the
    warnings the debugger interleaves are skipped and frame text may hold
    spaces (C++ templates, `anonymous namespace').
    """
    m = _KN_LINE.match(line)
    if not m:
        return None
    number, text = m.groups()
    text = text.strip()
    source = None
    s = _SOURCE.search(text)
    if s:
        source = f"{s.group(1)}:{s.group(2)}"
        text = text[:s.start()]
    text = _PERF_SUFFIX.sub("", text).strip()
    # Without symbols a frame is module+offset, and the offset is all that
    # tells two functions apart, so it stays (it is also what !analyze shows).
    name = _OFFSET.sub("", text) if "!" in text else text
    return Frame(number=int(number, 16), name=name, source=source, site=text)


def _split_markers(lines: Sequence[str], marker: str) -> Dict[str, List[str]]:
    """Split a batched command's output on `.echo <marker> <key>` lines."""
    out: Dict[str, List[str]] = {}
    current: Optional[str] = None
    for line in _clean(lines):
        if marker in line:
            rest = line.split(marker, 1)[1].split()
            current = rest[0] if rest else None
            if current is not None:
                out[current] = []
            continue
        if current is not None:
            out[current].append(line)
    return out


def _split_batches(lines: Sequence[str]) -> Dict[int, List[str]]:
    """Split a batched per-thread command's output on its .echo markers."""
    return {int(k): v for k, v in _split_markers(lines, _BATCH_MARKER).items() if k.isdigit()}


def _split_frames(lines: Sequence[str]) -> Dict[str, Dict[int, List[str]]]:
    """`dv` output per key and frame number, from the batched frame command."""
    out: Dict[str, Dict[int, List[str]]] = {}
    key = frame = None
    for line in _clean(lines):
        if _FRAME_MARKER in line:
            rest = line.split(_FRAME_MARKER, 1)[1].split()
            if len(rest) >= 2 and rest[1].isdigit():
                key, frame = rest[0], int(rest[1])
                out.setdefault(key, {})[frame] = []
            continue
        if key is not None and frame is not None:
            out[key][frame].append(line)
    return out


def parse_stacks(lines: Sequence[str]) -> Dict[int, List[Frame]]:
    """Frames per thread index, from the batched ``~N kn`` output."""
    stacks = {}
    for index, body in _split_batches(lines).items():
        stacks[index] = [f for f in (_frame(line) for line in body) if f]
    return stacks


def parse_frames(lines: Sequence[str]) -> List[Frame]:
    """Frames from a single ``kn`` output."""
    return [f for f in (_frame(line) for line in _clean(lines)) if f]


def parse_variables(lines: Sequence[str]) -> List[str]:
    """`name = value` lines from `dv /t /v`, without the location column."""
    out = []
    for line in lines:
        text = line.strip()
        if _KN_LINE.match(text) or text.startswith(_NOISE):
            continue  # the frame line `.frame` echoes, or a debugger message
        if " = " not in text:
            continue
        text = _DV_LOCATION.sub("", text)
        if _DV_UNAVAILABLE.match(text) or text.endswith("<value unavailable>"):
            continue  # optimized away: the name alone says nothing
        if "$" in text.partition(" = ")[0]:
            continue  # a compiler temporary such as `<begin>$L0`
        if len(text) > MAX_VALUE_CHARS:
            text = text[:MAX_VALUE_CHARS] + " ..."
        out.append(text)
    return out


def parse_module_detail(lines: Sequence[str]) -> str:
    """One line of version facts from `lmvm`."""
    fields = {}
    for line in lines:
        if ":" not in line:
            continue
        key, _, value = line.strip().partition(":")
        key = key.strip().lower()
        if key in ("timestamp", "file version", "product version", "image path") and value.strip():
            fields[key] = value.strip()
    parts = []
    if "file version" in fields:
        parts.append(f"file version {fields['file version']}")
    elif "product version" in fields:
        parts.append(f"product version {fields['product version']}")
    if "timestamp" in fields:
        parts.append(f"built {fields['timestamp']}")
    if "image path" in fields:
        parts.append(fields["image path"])
    return ", ".join(parts)


def parse_locks(lines: Sequence[str]) -> Tuple[List[CriticalSection], Optional[str]]:
    """Held critical sections from ``!locks``, and an error when it could not run."""
    cleaned = _clean(lines)
    for line in cleaned:
        lowered = line.lower()
        if "unable to read memory at ntdll!rtlcriticalsectionlist" in lowered:
            return [], ("this dump does not hold the critical section list (a minidump without "
                        "the process's data), so `!locks` could not read lock owners")
        if "unable to resolve ntdll" in lowered or "check your symbols" in lowered:
            return [], "ntdll symbols are missing, so `!locks` could not list critical sections"
        if "no export locks found" in lowered or "is not a valid extension" in lowered:
            return [], "`!locks` is not available in this debugger"
    sections: List[CriticalSection] = []
    current: Optional[dict] = None
    for line in cleaned:
        m = _CRITSEC.match(line.strip())
        if m:
            if current:
                sections.append(_finish_critsec(current))
            current = {"name": m.group(1), "address": _norm_addr(m.group(2))}
            continue
        if current is None:
            continue
        f = _FIELD.match(line.strip())
        if f:
            current[f.group(1).lower()] = f.group(2)
    if current:
        sections.append(_finish_critsec(current))
    return sections, None


def _finish_critsec(raw: dict) -> CriticalSection:
    owner = raw.get("owningthread")
    owner = owner.lower().lstrip("0") or None if owner else None
    if owner in (None, "x", "0"):
        owner = None
    try:
        lock_count = int(raw.get("lockcount", ""), 0)
    except ValueError:
        lock_count = None
    name = raw["name"]
    if name.endswith("+0"):
        name = name[:-2]
    return CriticalSection(name=name, address=raw["address"], owner_tid=owner, lock_count=lock_count)


def _norm_addr(text: str) -> str:
    return text.replace("`", "").lower().lstrip("0") or "0"


def parse_unloaded(lines: Sequence[str]) -> List[Tuple[str, int, int]]:
    """(name, start, end) of each module listed under "Unloaded modules" by ``lmf``."""
    out = []
    inside = False
    for line in _clean(lines):
        if line.strip().lower().startswith("unloaded modules"):
            inside = True
            continue
        m = re.match(r"^([0-9a-f`]+)\s+([0-9a-f`]+)\s+(\S+)", line.strip(), re.IGNORECASE)
        if inside and m:
            out.append((m.group(3), int(m.group(1).replace("`", ""), 16), int(m.group(2).replace("`", ""), 16)))
    return out


def parse_modules(lines: Sequence[str]) -> Dict[str, str]:
    """Module name (as the debugger spells it) -> image path, from ``lmf``."""
    modules = {}
    for line in _clean(lines):
        if line.strip().lower().startswith("unloaded modules"):
            break
        m = _MODULE_LINE.match(line.strip())
        if m and not line.strip().lower().startswith("start"):
            modules[m.group(1)] = m.group(2).strip()
    return modules


def parse_runaway(lines: Sequence[str]) -> Dict[int, float]:
    """User-mode CPU milliseconds per thread index, from ``!runaway 1``."""
    times = {}
    for line in _clean(lines):
        if "kernel mode time" in line.lower() or "elapsed time" in line.lower():
            break
        m = _RUNAWAY_LINE.match(line)
        if m:
            index, _, days, hours, minutes, seconds = m.groups()
            total = ((int(days) * 24 + int(hours)) * 60 + int(minutes)) * 60 + float(seconds)
            times[int(index)] = total * 1000
    return times


def parse_lock_wait(lines: Sequence[str], held: Dict[str, CriticalSection]) -> Optional[CriticalSection]:
    """The held section a thread is entering, from its ``kv`` arguments.

    Only the enter routines' argument columns are searched, and only an
    address `!locks` reported as held is accepted, so a stale home slot cannot
    produce a section that does not exist.
    """
    for line in _clean(lines):
        lowered = line.lower()
        if "criticalsection" not in lowered:
            continue
        args = line.split(" : ")
        searched = args[1] if len(args) >= 3 else line
        for candidate in _HEX_ARG.findall(searched):
            section = held.get(_norm_addr(candidate))
            if section is not None:
                return section
    return None


# --- Classification --------------------------------------------------------------

def _function(frame: str) -> str:
    """Lower-case function part of module!function, Zw* folded into Nt*."""
    name = frame.split("!", 1)[1] if "!" in frame else frame
    name = name.lower()
    if name.startswith("zw"):
        name = "nt" + name[2:]
    return name


def _module(frame: str) -> str:
    return frame.split("!", 1)[0].lower() if "!" in frame else frame.lower().split("+")[0]


def _is_critical_section_wait(frames: Sequence[str]) -> bool:
    return any(_function(f) in ("rtlentercriticalsection", "rtlpwaitoncriticalsection",
                                "rtlpentercriticalsectioncontended") for f in frames[:8])


#: (state, label, score) by the function a thread's top frames are in. Checked
#: in order, first match wins; scores rank how worth a look a thread is.
_WAIT_RULES: List[Tuple[Tuple[str, ...], str, str, int]] = [
    (("rtlentercriticalsection", "rtlpwaitoncriticalsection", "rtlpentercriticalsectioncontended"),
     "cs_wait", "waiting to enter a critical section", 70),
    (("rtlacquiresrwlockexclusive", "rtlacquiresrwlockshared",
      "rtlpacquiresrwlockexclusivecontended", "rtlpacquiresrwlocksharedcontended"),
     "srw_wait", "waiting for an SRW lock (owner not recorded)", 50),
    (("ldrpacquireloaderlock", "ldrlockloaderlock", "ldrploaddll", "ldrpinitializeprocess",
      "ldrpdrainworkqueue"),
     "loader_wait", "inside the loader (loader lock)", 55),
    (("rtlsleepconditionvariablesrw", "rtlsleepconditionvariablecs", "sleepconditionvariablesrw",
      "sleepconditionvariablecs"),
     "cv_wait", "waiting on a condition variable", 30),
    (("ntwaitforworkviaworkerfactory",),
     "pool_idle", "idle thread pool worker", 0),
    (("ntremoveiocompletion", "ntremoveiocompletionex"),
     "iocp_wait", "waiting for I/O completion", 5),
    (("ntusergetmessage", "ntuserwaitmessage", "ntusermsgwaitformultipleobjectsex", "ntuserpeekmessage"),
     "ui_wait", "waiting for window messages", 5),
    (("ntdelayexecution",),
     "sleep", "sleeping", 5),
    (("ntwaitforsingleobject", "ntwaitformultipleobjects", "ntwaitforalertbythreadid",
      "ntwaitforkeyedevent", "ntsignalandwaitforsingleobject", "ntwaitformultipleobjects32"),
     "wait", "waiting on a handle or event", 10),
]

_EXCEPTION_DISPATCH = ("kiuserexceptiondispatch", "kiuserexceptiondispatcher", "rtldispatchexception",
                       "unhandledexceptionfilter", "werpreportfault")


def classify(frames: Sequence[str], is_user) -> Tuple[str, str, int]:
    """(state, label, score) for one stack."""
    if not frames:
        return "unknown", "no stack could be read", 20
    functions = [_function(f) for f in frames]
    if any(fn in _EXCEPTION_DISPATCH for fn in functions):
        return "exception", "handling an exception", 80
    top_window = functions[:8]
    for names, state, label, score in _WAIT_RULES:
        if any(fn in names for fn in top_window):
            return state, label, score
    top = frames[0]
    if _module(top) == "ntdll" and _function(top).startswith("nt"):
        return "syscall", f"in a system call ({top})", 15
    if is_user(top):
        return "running_user", "running in your code", 60
    return "running", "running", 25


# --- Analysis --------------------------------------------------------------------

def _is_system_path(path: str) -> bool:
    lowered = path.lower().replace("/", "\\")
    return "\\windows\\" in lowered or lowered.startswith("\\systemroot\\")


def _third_party(modules: Dict[str, str]) -> List[str]:
    """Modules another product put into the process, such as antivirus hooks.

    Anything under Program Files outside the executable's own folder. Without
    a single known executable nothing is set apart.
    """
    def folder(path: str) -> str:
        return path.lower().replace("/", "\\").rsplit("\\", 1)[0]

    exes = [path for path in modules.values() if path.lower().endswith(".exe")]
    if len(exes) != 1:
        return []
    home = folder(exes[0])
    return sorted(
        name for name, path in modules.items()
        if "\\program files" in path.lower() and not folder(path).startswith(home)
    )


def analyze(data: TriageInput) -> Triage:
    threads = parse_threads(data.threads)
    by_index = {t.index: t for t in threads}
    by_tid = {t.tid: t for t in threads}
    warnings: List[str] = []

    stacks = parse_stacks(data.stacks)
    for index, frames in stacks.items():
        if index in by_index:
            by_index[index].detail = frames
            by_index[index].frames = [f.name for f in frames]
    for index, ms in parse_runaway(data.runaway).items():
        if index in by_index:
            by_index[index].user_ms = ms

    modules = parse_modules(data.modules)
    candidates = {
        name: path for name, path in modules.items()
        if not _is_system_path(path) and not name.lower().startswith(_RUNTIME_PREFIXES)
    }
    third_party = _third_party(candidates)
    user_modules = sorted((n for n in candidates if n not in third_party), key=str.lower)
    user_set = {name.lower() for name in user_modules}

    def is_user(frame: str) -> bool:
        return _module(frame) in user_set

    def bare(frame: str) -> Optional[str]:
        if "!" in frame or frame.startswith("0x") or _module(frame) not in user_set:
            return None
        return frame.split("+", 1)[0]

    unsymbolized = sorted({
        b for b in (bare(f) for t in threads for f in t.frames) if b
    } | {
        b for b in (bare(f.name) for f in parse_frames(data.exception_stack)) if b
    })
    if unsymbolized:
        warnings.append(
            "No symbols for " + ", ".join(unsymbolized) + ": its frames show only the module "
            "name, so different code paths in it can fall into one group. Add its PDB folder "
            "with symbols_path."
        )

    # Event thread and the exception context's stack.
    event_tid, event_description, event_code = parse_last_event(data.last_event)
    event_thread = by_tid.get(event_tid) if event_tid else None
    exception_detail = parse_frames(data.exception_stack)
    exception_frames = [f.name for f in exception_detail]
    dump_writer = None
    if event_thread is not None and event_code == "80000007":
        # A non-invasive attach (`cdb -pv`, as dump tools do) reports a wake on
        # whatever thread happened to be first. Nothing failed on it.
        warnings.append(
            "No exception in this dump: it was taken from outside while the process "
            "ran (the last event is the debugger's wake-up). Treating it as a hang or "
            "snapshot dump; every thread, the main one included, is ranked like the others."
        )
        event_thread = None
    elif event_thread is not None and event_code in (None, "80000003") and (
        not exception_frames or _function(exception_frames[0]) in _BREAK_IN_FUNCTIONS
    ):
        # A dump taken by a tool, a watchdog or the process itself records the
        # break that took it as the last event. That thread is not the problem.
        warnings.append(
            f"No exception in this dump: the last event is a break on thread "
            f"{event_thread.index}, which is usually just the thread or tool that "
            f"wrote the dump. Treating it as a hang or snapshot dump."
        )
        dump_writer = event_thread.index
        event_thread = None
    record = parse_exception_record(data.exception_record)
    event_facts = _event_facts(record, data, exception_detail, event_code) if event_thread is not None else []
    if event_thread is not None and event_code in _CODE_NAMES and (
        not event_description or event_description.lower().startswith(("unknown", "security check"))
    ):
        event_description = _CODE_NAMES[event_code]

    # Locks.
    sections, locks_error = parse_locks(data.locks)
    if locks_error:
        advice = (
            "A full dump (`.dump /ma`, or Task Manager's \"Create dump file\") has it."
            if "minidump" in locks_error else
            "Add the Microsoft symbol server to the symbol path."
        )
        warnings.append(locks_error + "; lock owners and deadlocks are not reported. " + advice)
    held = {s.address: s for s in sections if s.owner_tid}
    owner_index: Dict[str, int] = {}
    for section in held.values():
        owner = by_tid.get(section.owner_tid)
        if owner is not None:
            owner_index[section.address] = owner.index
    waits_for: Dict[int, CriticalSection] = {}
    for index, lines in data.lock_waits.items():
        section = parse_lock_wait(lines, held)
        if section is not None:
            waits_for[index] = section

    # Without `!locks` (a minidump), the waiters' own stacks still say which
    # section each one is entering; only the owner is unknown.
    unverified: Dict[str, Tuple[str, List[int]]] = {}
    if not held:
        for index, lines in sorted(data.lock_waits.items()):
            address = waited_section_address(lines)
            if address is None:
                continue
            name = parse_symbol_name(data.lock_names.get(address, [])) or address
            unverified.setdefault(address, (name, []))[1].append(index)
    if len(unverified) > 1:
        warnings.append(
            "Threads wait on " + str(len(unverified)) + " different critical sections at once ("
            + ", ".join(name for name, _ in unverified.values()) + "). That fits a lock-order "
            "deadlock, but this dump cannot show who owns them."
        )

    deadlocks = _find_cycles(waits_for, owner_index)
    refs = _run_refs(data, lambda command: data.refs.get(command, [])) if data.refs else None
    holder_notes: Dict[int, List[str]] = {}
    if refs is not None:
        for report in refs.reports:
            if report.target.kind == "pointer":
                continue
            if report.target.kind == "buffer":
                for holder in report.holders:
                    holder_notes.setdefault(holder, []).append(
                        f"runs code that uses {report.target.label}, the heap block just before the "
                        "damaged one: the likely writer past its end (see below)")
                continue
            waiters = sorted(set(report.target.waiters))
            for holder in report.holders:
                verb = "set" if report.target.kind == "handle" else "release"
                holder_notes.setdefault(holder, []).append(
                    f"could {verb} {report.target.kind} {report.target.label} that "
                    f"{_who(waiters)} wait{'s' if len(waiters) == 1 else ''} for: it is inside "
                    "code that takes or signals it (read from the code, see below)")
        for cycle in refs.cycles:
            if not any(set(cycle) <= set(c) for c in deadlocks):
                for index in cycle:
                    holder_notes.setdefault(index, []).append("part of the wait cycle below")
    if refs is not None and refs.heap_facts:
        event_facts.extend(refs.heap_facts)
    pool_notes = _pool_notes(threads, is_user)
    for stall in (refs.pools if refs is not None else []):
        also = (f" {_who(stall.also_waiting).capitalize()} wait{'s' if len(stall.also_waiting) == 1 else ''} "
                f"at the same place ({stall.wait_site}), likely for a result from this pool."
                if stall.also_waiting else "")
        note = (f"every thread of this pool ({len(stall.threads)} threads) is blocked inside a task: the "
                f"loop at {stall.dispatch} calls each task through a pointer (`{stall.instruction}`), and "
                f"each of them waits at {stall.wait_site}, below that call, instead of back in the loop "
                "waiting for new work. No worker is free, so if what the tasks wait for is queued to this "
                "same pool, it can never start (thread pool starvation)." + also)
        for index in stall.threads:
            pool_notes.setdefault(index, note)
    in_deadlock = {i for cycle in deadlocks for i in cycle}
    in_refs_cycle = {i for cycle in (refs.cycles if refs else []) for i in cycle}
    owners = set(owner_index.values())
    blocking_owners = {owner_index[s.address] for s in waits_for.values() if s.address in owner_index}
    srw_waiters = any(classify(t.frames, is_user)[0] == "srw_wait" for t in threads)
    same_stack: Dict[Tuple[str, ...], int] = {}
    for thread in threads:
        same_stack[tuple(thread.frames)] = same_stack.get(tuple(thread.frames), 0) + 1

    # Group identical stacks. The event thread always stands alone.
    groups: Dict[Tuple, Group] = {}
    for thread in threads:
        state, label, score = classify(thread.frames, is_user)
        has_user = any(is_user(f) for f in thread.frames)
        if state in ("pool_idle", "iocp_wait", "ui_wait", "sleep", "wait", "cv_wait") and not has_user:
            score = 0
        elif has_user and state not in ("running_user",):
            score += 10
        if thread.index == dump_writer:
            state, label, score = "dump_writer", "the break that took the dump (last event)", 0
        # An exclusive lock has one holder, so a stack many threads share is
        # not it; nor is a loop parked in a sleep or a completion port.
        candidate_holder = (
            srw_waiters and has_user and state in ("wait", "cv_wait", "syscall")
            and same_stack[tuple(thread.frames)] == 1
        )
        if candidate_holder:
            score = max(score, 45)
        spinning_candidate = bool(unverified) and state == "running_user"
        if spinning_candidate:
            score = max(score, 85)
        if thread.index in owners:
            score = max(score, 90 if thread.index in blocking_owners else 70)
        if thread.index in holder_notes:
            score = max(score, 80)
        if thread.index in pool_notes:
            score = max(score, 75)
        if thread.index in in_deadlock or thread.index in in_refs_cycle:
            score = 95
        if event_thread is not None and thread.index == event_thread.index:
            score = 100
        key = (
            ("event",) if score == 100 else
            ("deadlock", thread.index) if thread.index in in_deadlock else
            ("owner", thread.index) if thread.index in owners or thread.index in holder_notes else
            ("stack", tuple(thread.frames))
        )
        group = groups.get(key)
        if group is None:
            group = groups[key] = Group(
                state=state, label=label, score=score, threads=[], frames=thread.frames,
                detail=thread.detail,
                variables={
                    n: parse_variables(v)
                    for n, v in data.variables.get(str(thread.index), {}).items()
                },
            )
            if spinning_candidate:
                group.notes.append(
                    "running in your code while other threads wait for a critical section "
                    "whose owner this dump cannot show: a candidate owner"
                )
            group.notes.extend(holder_notes.get(thread.index, []))
            if thread.index in pool_notes:
                group.notes.append(pool_notes[thread.index])
            if candidate_holder:
                group.notes.append(
                    "blocked with your code on the stack while other threads wait for an SRW "
                    "lock: a candidate holder, if this code takes that lock"
                )
        group.threads.append(thread)

    ordered = sorted(groups.values(), key=lambda g: (-g.score, -len(g.threads), g.threads[0].index))
    for group in ordered:
        _annotate(group, waits_for, held, owner_index, by_index, in_deadlock, unverified)

    next_commands = _next_commands(event_thread, exception_frames, ordered, held, owner_index, waits_for)
    findings = _event_findings(event_thread, exception_detail, record, data, modules, third_party,
                               refs, is_user) if event_thread is not None else []
    findings += _findings(refs, deadlocks, waits_for, by_index, pool_notes, is_user)
    exception_variables = {n: parse_variables(v) for n, v in data.variables.get("exception", {}).items()}
    module_details = {
        name: detail for name, detail in
        ((name, parse_module_detail(lines)) for name, lines in data.module_details.items())
        if detail
    }

    return Triage(
        thread_count=len(threads), event_thread=event_thread,
        event_description=event_description, event_code=event_code,
        exception_frames=exception_frames, exception_detail=exception_detail,
        exception_variables=exception_variables, groups=ordered, critical_sections=sections,
        waits_for=waits_for, deadlocks=deadlocks, user_modules=user_modules,
        module_details=module_details, warnings=warnings, next_commands=next_commands,
        event_facts=event_facts, unverified_locks=unverified, third_party=third_party,
        refs=refs, findings=findings,
    )


def _where(thread: Optional[ThreadInfo], is_user) -> str:
    """The thread's innermost frame of your own, with its source line when known."""
    if thread is None:
        return ""
    for i, frame in enumerate(thread.frames):
        if is_user(frame):
            info = thread.detail[i] if len(thread.detail) == len(thread.frames) else None
            return f" in {frame}" + (f" ({info.source})" if info is not None and info.source else "")
    return ""


#: Thread pool and system frames that say what kind of callback ran.
_CALLBACK_KINDS = (
    ("tpptimerpexecutecallback", "a thread pool timer callback (CreateThreadpoolTimer / SetThreadpoolTimer)"),
    ("tppworkpexecutecallback", "a thread pool work callback (SubmitThreadpoolWork)"),
    ("tppwaitpexecutecallback", "a thread pool wait callback (SetThreadpoolWait)"),
    ("tppiopexecutecallback", "a thread pool I/O callback"),
    ("rtlpfiretimer", "a timer queue callback (CreateTimerQueueTimer)"),
    ("usercallwinproc", "a window procedure (a window or subclass it created)"),
    ("basethreadinitthunk", "a thread it started"),
)


def _event_findings(event_thread, detail: Sequence[Frame], record, data, modules: Dict[str, str],
                    third_party: Sequence[str], refs, is_user) -> List[str]:
    """Findings about whose module the crash is in."""
    out: List[str] = []
    frames = [f.name for f in detail]
    if not frames:
        return out
    index = event_thread.index

    def where(i: int) -> str:
        f = detail[i]
        return f.name + (f" ({f.source})" if f.source else "")

    unloaded = None
    if frames[0].lower().startswith("<unloaded_"):
        unloaded = frames[0][len("<Unloaded_"):].split(">", 1)[0]
    elif record.access_address and _unloaded_at(record.access_address, data):
        unloaded = _unloaded_at(record.access_address, data)[0]
    if unloaded:
        below = " ".join(f.lower() for f in frames[1:6])
        kind = next((text for key, text in _CALLBACK_KINDS if key in below), "a callback")
        caller = next((where(i) for i in range(1, len(frames)) if is_user(frames[i])), None)
        out.append(
            f"Code ran in {unloaded} after it was unloaded: thread {index} crashed at {frames[0]}, "
            f"called by {kind}" + (f" from {caller}" if caller else "") + ". Something "
            f"{unloaded} set up was still active when it was unloaded, and fired into the empty "
            f"address range. The fix is in {unloaded}'s shutdown (or in whoever unloads it): cancel "
            "and wait for that callback, timer or thread before the DLL is freed.")
    others = {name.lower(): name for name in third_party}
    for i, frame in enumerate(frames):
        module = _module(frame)
        if module in others:
            path = modules.get(others[module], "")
            caller = next((j for j in range(i + 1, len(frames)) if is_user(frames[j])), None)
            text = (f"The crash is inside {others[module]}" + (f" ({path})" if path else "")
                    + ", a module of another product loaded into your process, not your code")
            hook = next((h for h in (refs.import_hooks if refs else []) if caller is not None
                         and h[0].lower() == _strip_frame(frames[caller]).lower()), None)
            if caller is not None:
                text += f". Your {where(caller)} called into it"
                if hook:
                    text += (f" through its import of {hook[1]}, and that import slot now points to "
                             f"{hook[2]} instead of the DLL that exports it: the other product "
                             "redirected (hooked) the call")
            text += (". Unless the arguments your code passed are wrong, report it to that product's "
                     "vendor or exclude your process from it.")
            out.append(text)
            break
        if is_user(frame):
            break
    return out


def _strip_frame(frame: str) -> str:
    return re.sub(r"\+0x[0-9a-f]+$", "", frame, flags=re.IGNORECASE)


def _findings(refs, deadlocks, waits_for, by_index, pool_notes, is_user) -> List[str]:
    """The causes the code and the lock state point to, strongest first."""
    out: List[str] = []
    for cycle in deadlocks:
        steps = [f"thread {i}{_where(by_index.get(i), is_user)} waits for critical section "
                 f"{waits_for[i].name}, owned by thread {cycle[(n + 1) % len(cycle)]}"
                 for n, i in enumerate(cycle)]
        out.append("A deadlock: " + "; ".join(steps) + ". Each waits for the next, so none can move. "
                   "Check the order these functions take the locks in.")
    if refs is not None:
        for cycle in refs.cycles:
            if any(set(cycle) <= set(d) for d in deadlocks):
                continue
            steps = []
            for n, index in enumerate(cycle):
                nxt = cycle[(n + 1) % len(cycle)]
                label, kind = next(((label, kind) for label, kind, holders in refs.edges.get(index, [])
                                    if nxt in holders), ("?", "object"))
                verb = "can set" if kind == "handle" else "can release"
                if kind == "work callback":
                    steps.append(f"thread {index}{_where(by_index.get(index), is_user)} waits in {label} for "
                                 f"the pool's running callbacks to finish, and thread {nxt} is running one")
                    continue
                steps.append(f"thread {index}{_where(by_index.get(index), is_user)} waits for {kind} "
                             f"`{label}`, which thread {nxt} {verb}")
            pool = any(kind == "work callback" for i in cycle for _, kind, _ in refs.edges.get(i, []))
            out.append("A deadlock through locks and events: " + "; ".join(steps) + ". Each waits for "
                       "the next, so none can move. " + (
                           "Do not wait for thread pool callbacks while holding a lock a callback takes: "
                           "release it first, or have the callback not take it. " if pool else
                           "Check the order these functions take the locks and set the events in ")
                       + "(read from the code: a dump does not record SRW lock holders or who would set "
                       "an event).")
        out.extend(refs.notes)
        out.extend(r.summary for r in refs.reports if r.summary)
    seen = set()
    for index in sorted(pool_notes):
        note = pool_notes[index]
        if note not in seen:
            seen.add(note)
            out.append("Thread pool starvation: " + note[0].lower() + note[1:].rstrip(".") + ".")
    return out


def _demangle_type(name: str) -> str:
    """`.?AVruntime_error@std@@` -> `std::runtime_error`; anything odder as is."""
    m = re.fullmatch(r"\.\?A[VU](\w+(?:@\w+)*)@@", name.strip())
    if not m:
        return name.strip()
    return "::".join(reversed(m.group(1).split("@")))


def _readable(lines: Sequence[str]) -> Optional[str]:
    text = " ".join(line.strip() for line in lines if line.strip())
    if not text or text.lower().startswith(("memory access error", "couldn't", "unable", "^")):
        return None
    if "error" in text.lower() and "memory" in text.lower():
        return None
    if text.startswith("<") and text.endswith(">"):
        return None  # `.printf %ma` could not read it, e.g. `<Win32 error 0n30>`
    return text


#: Byte patterns that mean a pointer was read from memory that never held one.
_FILL_PATTERNS = {
    "41414141": "0x41 is 'A': the pointer was overwritten by text, as in a buffer overflow",
    "cccccccc": "0xCC fills uninitialized stack in debug builds: a pointer never set",
    "cdcdcdcd": "0xCD fills fresh heap blocks in debug builds: a pointer read from uninitialized memory",
    "dddddddd": "0xDD fills freed blocks in the debug CRT: a pointer read from freed memory (use after free)",
    "feeefeee": "0xFEEEFEEE fills freed heap memory: a pointer read from freed memory (use after free)",
    "abababab": "0xABABABAB guards the end of heap blocks: a read past the end of an allocation",
    "fdfdfdfd": "0xFD guards debug heap blocks: a read past the end of an allocation",
    "baadf00d": "0xBAADF00D fills fresh LocalAlloc/HeapAlloc memory: a pointer never set",
}


def _fill_pattern(address: str) -> Optional[str]:
    """A plain explanation when the address is a well-known fill pattern."""
    digits = address.replace("`", "").lower()
    meaning = _FILL_PATTERNS.get(digits[-8:]) if len(digits) >= 8 else None
    return f"The address is a fill pattern ({meaning})." if meaning else None


def _unloaded_at(address: str, data: TriageInput) -> Optional[Tuple[str, int, int]]:
    try:
        value = int(address.replace("`", ""), 16)
    except ValueError:
        return None
    return next((u for u in parse_unloaded(data.modules) if u[1] <= value < u[2]), None)


def _event_facts(record: ExceptionRecord, data: TriageInput, frames: Sequence[Frame],
                 event_code: Optional[str] = None) -> List[str]:
    """What the exception record and the faulting stack say, in plain words."""
    facts: List[str] = []
    code = record.code or event_code
    if record.access and record.access_address:
        address = record.access_address
        facts.append(f"It tried to {record.access} address {address}.")
        pattern = _fill_pattern(address)
        if record.access == "execute" and _near_null(address) or (
            frames and frames[0].name.lower() in ("0x0", "0")
        ):
            facts.append("The instruction pointer is 0: a call through a null function pointer "
                         "or a null object's virtual function. The caller is the next frame.")
        elif pattern:
            facts.append(pattern)
        elif _unloaded_at(address, data):
            name, start, end = _unloaded_at(address, data)
            facts.append(f"That address is inside {name}, which was loaded at {start:x}-{end:x} and has been "
                         "unloaded: code still ran (or was called back) into a DLL after it was unloaded.")
        elif record.access == "execute":
            facts.append("It jumped to an address that is not code (data or the stack), and DEP "
                         "stopped it: a corrupted return address or function pointer, often "
                         "from a buffer overrun on the stack.")
        elif _near_null(address):
            facts.append("The address is within the first 64 KB: a null pointer dereference "
                         "(a field at that offset from a null pointer).")
        else:
            wanted = _norm_addr(address)
            for frame_number, lines in sorted(data.variables.get("exception", {}).items()):
                for line in parse_variables(lines):
                    name, _, value = line.partition(" = ")
                    hexes = re.findall(r"0x([0-9a-f`]+)", value, re.IGNORECASE)
                    if any(_norm_addr(h) == wanted for h in hexes):
                        where = next((f.name for f in frames if f.number == frame_number), "")
                        facts.append(f"That is the value of `{name.split()[-1]}` in {where}.")
                        break
                else:
                    continue
                break
            facts.append("Nothing readable was there when it crashed: memory already freed (use "
                         "after free), a pointer never set, or a corrupted one.")
    if code == "c0000409" and record.subcode:
        reason = _FAST_FAIL.get(record.subcode, record.subcode_name or record.subcode)
        facts.append(f"Fail fast code {record.subcode} {record.subcode_name}: {reason}.".replace("  ", " "))
    if code == "c0000374":
        where = next((f.name for f in frames if _module(f.name) not in ("ntdll", "kernelbase", "kernel32")), None)
        facts.append(
            "The heap found its own data damaged" + (f" during a call from {where}" if where else "")
            + ": a double free, a write past a block, or a write to freed memory. The damage may "
            "have been done earlier by other code; page heap (`gflags /p /enable <app>.exe /full`) "
            "stops the program at the bad write itself."
        )
    if code == "c00000fd" and frames:
        top = frames[0].name
        run = 0
        for frame in frames:
            if frame.name != top:
                break
            run += 1
        if run >= 3 and "!" in top:
            more = " The stack goes deeper than the frames read." if run == len(frames) else ""
            facts.append(f"The top {run} frames read are all {top}: unbounded recursion.{more}")
    if data.cxx:
        try:
            count = int((data.cxx.get("count") or ["0"])[0].strip())
        except ValueError:
            count = 0
        types = []
        for i in range(min(count, 4)):
            text = _readable(data.cxx.get(f"type{i}", []))
            if text:
                types.append(_demangle_type(text))
        if types:
            line = f"Unhandled C++ exception of type {types[0]}"
            if len(types) > 1:
                line += " (catchable as " + ", ".join(types[1:]) + ")"
            what = _readable(data.cxx.get("what", [])) if any(
                "exception" in t for t in types) else None
            if what and len(what) > MAX_VALUE_CHARS:
                what = what[:MAX_VALUE_CHARS] + " ..."
            line += f', what(): "{what}"' if what else (
                "; its message is on the heap, which this dump does not hold" if any(
                    "exception" in t for t in types) else "")
            facts.append(line + ".")
    return facts


_LIBRARY_PREFIXES = ("std::", "concurrency::", "`", "invoke_main", "__scrt", "__acrt", "_guard", "__guard")


def _own_function(frame: str) -> bool:
    """A function of your own, not a library template or a startup wrapper."""
    if "!" not in frame:
        return False
    fn = frame.split("!", 1)[1]
    lowered = fn.lower()
    return not lowered.startswith(_LIBRARY_PREFIXES) and "<lambda" not in lowered


_WAIT_STATES = ("cv_wait", "wait", "srw_wait", "cs_wait")


def _pool_notes(threads: Sequence[ThreadInfo], is_user) -> Dict[int, str]:
    """Notes for pools whose every worker is blocked inside a work item.

    Threads that share the outermost function of your own (the worker loop)
    form a pool. When every one of them waits inside a deeper function (a
    task) instead of in the loop's own wait for work, no worker is free: any
    work those tasks wait for that is queued to the same pool can never start.
    """
    pools: Dict[str, List[Tuple[ThreadInfo, str, str]]] = {}
    for t in threads:
        own = [f for f in t.frames if is_user(f) and _own_function(f)]
        if not own:
            continue
        state = classify(t.frames, is_user)[0]
        pools.setdefault(own[-1], []).append((t, own[0], state))
    notes: Dict[int, str] = {}
    for loop, members in pools.items():
        if len(members) < 2 or any(task == loop or state not in _WAIT_STATES for _, task, state in members):
            continue
        # The wait has to go through library code above the task (a future,
        # a condition variable, a join): a task blocked on its own handle is
        # not waiting for other work.
        if not all(t.frames and not _own_function(next((f for f in t.frames if is_user(f)), ""))
                   for t, _, _ in members):
            continue
        tasks = sorted({task for _, task, _ in members})
        waits = sorted({
            t.frames[t.frames.index(task) - 1] for t, task, _ in members
            if t.frames.index(task) > 0 and not _own_function(t.frames[t.frames.index(task) - 1])
        })
        how = f" (in {waits[0]})" if len(waits) == 1 else ""
        note = (f"every thread of this pool ({len(members)} threads running {loop}) is blocked inside "
                f"{', '.join(tasks)}{how}, and none is waiting for new work: if what they wait for "
                "is queued to this same pool, it can never start (thread pool starvation)")
        for t, _, _ in members:
            notes[t.index] = note
    return notes


def _find_cycles(waits_for: Dict[int, CriticalSection], owner_index: Dict[str, int]) -> List[List[int]]:
    """Cycles in the thread -> waited section -> owner thread graph."""
    edges = {}
    for thread, section in waits_for.items():
        owner = owner_index.get(section.address)
        if owner is not None:
            edges[thread] = owner
    cycles: List[List[int]] = []
    seen: set = set()
    for start in sorted(edges):
        path: List[int] = []
        node = start
        while node in edges and node not in path and node not in seen:
            path.append(node)
            node = edges[node]
        if node in path:
            cycle = path[path.index(node):]
            if not any(set(cycle) == set(c) for c in cycles):
                cycles.append(cycle)
        seen.update(path)
    return cycles


def _who(indexes: Sequence[int]) -> str:
    return (f"thread {indexes[0]}" if len(indexes) == 1
            else f"threads {_ranges(indexes)}")


def _annotate(group, waits_for, held, owner_index, by_index, in_deadlock, unverified=None) -> None:
    """Notes on lock ownership, one line per fact, threads that share it merged."""
    facts: Dict[str, List[int]] = {}
    order: List[str] = []

    def add(text: str, index: int) -> None:
        if text not in facts:
            facts[text] = []
            order.append(text)
        facts[text].append(index)

    for thread in group.threads:
        owned = [s for s in held.values() if owner_index.get(s.address) == thread.index]
        for section in owned:
            add(f"owns critical section {section.name}", thread.index)
        section = waits_for.get(thread.index)
        if section is not None:
            owner = owner_index.get(section.address)
            if owner is not None:
                add(f"waits for {section.name}, owned by thread {owner}", thread.index)
            else:
                add(f"waits for {section.name}, owned by OS thread {section.owner_tid}, which is "
                    f"not in this process's thread list: it exited without leaving the critical "
                    f"section (an orphaned lock)", thread.index)
        for name, waiters in (unverified or {}).values():
            if thread.index in waiters:
                add(f"waits for critical section {name} (read from its stack; this dump does "
                    f"not record the owner)", thread.index)
        if thread.index in in_deadlock:
            add("part of the deadlock above", thread.index)
    for text in order:
        indexes = facts[text]
        verb_fix = text if len(indexes) == 1 else (
            text.replace("owns ", "own ", 1).replace("waits ", "wait ", 1)
        )
        group.notes.append(f"{_who(indexes)} {verb_fix}" if not text.startswith("part of")
                           else f"{_who(indexes)} {'is' if len(indexes) == 1 else 'are'} {text}")
    if group.state == "srw_wait":
        group.notes.append(
            "SRW locks do not record their owner. The holder is usually a thread that "
            "took the same lock in your code and is now blocked elsewhere; check the "
            "groups above that wait with your code on the stack."
        )


def _next_commands(event_thread, exception_frames, groups, held, owner_index, waits_for) -> List[str]:
    commands = []
    if event_thread is not None:
        if exception_frames:
            commands.append(f"`.ecxr; kP` - the faulting thread {event_thread.index}'s stack with parameter values")
        else:
            commands.append(f"`~{event_thread.index}s; kP` - the event thread's stack with parameters")
    for section in held.values():
        owner = owner_index.get(section.address)
        if owner is not None:
            commands.append(f"`!cs -s {section.address}` - {section.name} and its owner, thread {owner}")
    for group in groups:
        if group.score >= 40 and group.score < 100 and len(commands) < 8:
            first = group.threads[0].index
            commands.append(f"`~{first}s; kP` - {group.label} (thread {first}), with parameter values")
    return commands[:8]


# --- Rendering ---------------------------------------------------------------------

def _ranges(indexes: Iterable[int]) -> str:
    values = sorted(set(indexes))
    parts = []
    start = prev = None
    for value in values:
        if start is None:
            start = prev = value
        elif value == prev + 1:
            prev = value
        else:
            parts.append(f"{start}" if start == prev else f"{start}-{prev}")
            start = prev = value
    if start is not None:
        parts.append(f"{start}" if start == prev else f"{start}-{prev}")
    return ", ".join(parts)


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _render_frames(frames: Sequence[str], is_user, limit: int = MAX_SHOWN_FRAMES,
                   detail: Sequence[Frame] = (), variables: Optional[Dict[int, List[str]]] = None,
                   indent: str = "") -> List[str]:
    """A stack, your frames marked `>` with file:line and any variables read.

    A run of the same function at the same line (recursion) is shown once with
    a count, so it does not push the rest of the stack out of view.
    """
    lines = []
    by_name = list(detail) if len(detail) == len(frames) else []
    shown = 0
    i = 0
    while i < len(frames) and shown < limit:
        frame = frames[i]
        info = by_name[i] if by_name else None
        run = 1
        while (i + run < len(frames) and frames[i + run] == frame
               and (not by_name or by_name[i + run].source == (info.source if info else None))):
            run += 1
        user = is_user(frame)
        text = frame
        if user and info is not None and info.source:
            text += f"  ({info.source})"
        if run >= 3 and "!" in frame:
            text += f"  x {run} (recursion)"
        elif run >= 3:
            text += f"  x {run}"
        lines.append(indent + ("  > " if user else "    ") + text)
        if user and info is not None and variables and variables.get(info.number):
            values = variables[info.number]
            for value in values[:MAX_VARIABLES_PER_FRAME]:
                lines.append(indent + "        " + value)
            if len(values) > MAX_VARIABLES_PER_FRAME:
                lines.append(indent + f"        ... {len(values) - MAX_VARIABLES_PER_FRAME} more variables")
        if run < 3:
            run = 1
        i += run
        shown += 1
    if i < len(frames):
        lines.append(indent + f"    ... {len(frames) - i} more frames")
    return lines


def _first_user(frames: Sequence[str], is_user) -> Optional[str]:
    return next((f for f in frames if is_user(f)), None)


def _one_line(group: Group, is_user) -> str:
    where = group.frames[0] if group.frames else "?"
    source = ""
    for i, frame in enumerate(group.frames):
        if is_user(frame):
            where = frame
            if i < len(group.detail) and group.detail[i].source:
                source = f" ({group.detail[i].source})"
            break
    return (f"- {len(group.threads)} x {group.label} in {where}{source} "
            f"({_ranges(t.index for t in group.threads)})")


def _render_refs(refs: "code_refs.RefsResult", deadlocks: Sequence[Sequence[int]]) -> List[str]:
    out: List[str] = []
    new_cycles = [c for c in refs.cycles if not any(set(c) <= set(d) for d in deadlocks)]
    if new_cycles:
        out.append("### Deadlock through locks and events, read from the code")
        for cycle in new_cycles:
            steps = []
            for i, index in enumerate(cycle):
                nxt = cycle[(i + 1) % len(cycle)]
                what = next(((label, kind) for label, kind, holders in refs.edges.get(index, [])
                             if nxt in holders), ("?", "object"))
                steps.append(f"thread {index} waits for {what[1]} {what[0]}, which thread {nxt} can release")
            out.append("- " + "; ".join(steps) + f" ({' -> '.join(str(i) for i in cycle + cycle[:1])}).")
        out.append("- SRW lock holders and event setters are not recorded in a dump; they are read "
                   "from which functions take the lock or set the event and which threads are "
                   "inside those functions now.")
        out.append("")
    reports = [r for r in refs.reports if r.touchers or r.facts]
    if reports:
        out.append("### Who else touches it, from the code")
        for report in reports:
            t = report.target
            waiters = sorted(set(t.waiters))
            who = f"; {_who(waiters)} {'is' if len(waiters) == 1 else 'are'} on it" if waiters else ""
            out.append(f"- `{t.label}`: {t.why}{who}.")
            for toucher in report.touchers:
                inside = f" (thread{'s' if len(toucher.threads) > 1 else ''} "\
                         f"{_ranges(toucher.threads)} inside now)" if toucher.threads else ""
                out.append(f"  - {toucher.function}: {', '.join(toucher.actions)}{inside}")
            for fact in report.facts:
                out.append(f"  - {fact}")
        out.append("")
    return out


def render(triage: Triage) -> str:
    user_set = {name.lower() for name in triage.user_modules}

    def is_user(frame: str) -> bool:
        return _module(frame) in user_set

    out: List[str] = []
    interesting = [g for g in triage.groups if g.score > 0]
    ignorable = [g for g in triage.groups if g.score == 0]
    idle = sum(len(g.threads) for g in ignorable)
    out.append(
        f"## Thread triage: {_count(triage.thread_count, 'thread')}, "
        f"{_count(len(triage.groups), 'group')}, {idle} idle"
    )
    if triage.user_modules:
        shown = triage.user_modules[:MAX_LISTED_MODULES]
        more = len(triage.user_modules) - len(shown)
        out.append("Your modules (frames marked `>`): " + ", ".join(shown)
                   + (f" and {more} more" if more > 0 else ""))
        for name in shown:
            if name in triage.module_details:
                out.append(f"- {name}: {triage.module_details[name]}")
    if triage.third_party:
        out.append("Other products loaded into the process (not marked as yours; injected "
                   "hooks such as antivirus are a known crash cause): " + ", ".join(triage.third_party))
    out.append("")
    if triage.headline:
        out.append(f"**Read this first:** {triage.headline}")
        out.append("")
    if triage.findings:
        out.append("### Most likely cause")
        out.extend(f"- {finding}" for finding in triage.findings)
        out.append("- Each point is read from the code and the threads below, and names the lines to "
                   "check in your source.")
        out.append("")

    if triage.event_thread is not None:
        t = triage.event_thread
        code = f" ({triage.event_code})" if triage.event_code else ""
        out.append(f"### Event: {triage.event_description or 'last event'}{code} on thread {t.index} (tid {t.tid})")
        out.extend(f"- {fact}" for fact in triage.event_facts)
        if triage.exception_frames:
            out.append("Stack at the exception (`.ecxr`), with the variables of your frames:")
            out.extend(_render_frames(
                triage.exception_frames, is_user,
                detail=triage.exception_detail, variables=triage.exception_variables,
            ))
        elif t.frames:
            out.append("Stack:")
            out.extend(_render_frames(t.frames, is_user, detail=t.detail))
        out.append("")

    if triage.deadlocks:
        out.append("### Deadlock")
        for cycle in triage.deadlocks:
            steps = []
            for index in cycle:
                section = triage.waits_for[index]
                steps.append(f"thread {index} waits for {section.name}")
            out.append("- " + "; ".join(steps) + f"; each is owned by the next thread in the cycle ({' -> '.join(str(i) for i in cycle + cycle[:1])}).")
        out.append("")

    if triage.refs is not None:
        out.extend(_render_refs(triage.refs, triage.deadlocks))

    out.append("### Threads worth a look, most suspicious first")
    candidates = [g for g in interesting if not (triage.event_thread and g.score == 100)]
    # Ordinary waits (a handle, a sleep, a completion port) with nothing tying
    # them to a lock or the event take one line each, below.
    detailed = [g for g in candidates if g.score >= MIN_DETAILED_SCORE or g.notes]
    quiet = [g for g in candidates if g not in detailed]
    if not detailed:
        out.append("None beyond the event thread: every other thread is idle or in an ordinary wait.")
    for n, group in enumerate(detailed[:MAX_DETAILED_GROUPS], 1):
        ids = _ranges(t.index for t in group.threads)
        count = len(group.threads)
        noun = "thread" if count == 1 else "threads"
        cpu = [t.user_ms for t in group.threads if t.user_ms]
        cpu_note = f", {max(cpu):.0f} ms user CPU" if cpu else ""
        out.append(f"{n}. {count} {noun} ({ids}): {group.label}{cpu_note}")
        for note in group.notes:
            out.append(f"   - {note}")
        out.extend(_render_frames(
            group.frames, is_user, detail=group.detail, variables=group.variables, indent="  ",
        ))
    rest = detailed[MAX_DETAILED_GROUPS:]
    if rest:
        out.append(f"... and {len(rest)} more groups:")
        for group in rest:
            out.append(_one_line(group, is_user))
    out.append("")

    if quiet:
        out.append("### Ordinary waits, one line each")
        for group in quiet:
            out.append(_one_line(group, is_user))
        out.append("")

    if ignorable:
        out.append("### Idle, collapsed")
        for group in ignorable:
            where = group.frames[0] if group.frames else "?"
            entry = next((f for f in reversed(group.frames) if "threadstart" not in f.lower() and "initthunk" not in f.lower()), where)
            out.append(f"- {len(group.threads)} x {group.label}: {where} ... {entry} ({_ranges(t.index for t in group.threads)})")
        out.append("")

    if triage.warnings:
        out.append("### Limits of this summary")
        for warning in triage.warnings:
            out.append(f"- {warning}")
        out.append("")

    if triage.next_commands:
        out.append("### Next commands")
        for command in triage.next_commands:
            out.append(f"- {command}")

    return "\n".join(out).rstrip() + "\n"


def _machine(session, timeout: int) -> Tuple[int, bool]:
    """(pointer size, is a WOW64 dump) from the effective machine.

    A 32-bit process dumped by a 64-bit tool (64-bit Task Manager, procdump
    -64, a 64-bit cdb) is a WOW64 dump: every thread shows only the 64-bit
    syscall layer. Switching the view (`.effmach x86`, `!wow64exts.sw`) did not
    recover the 32-bit stacks reliably on such dumps, so the report says so
    instead of guessing.
    """
    machine = " ".join(_clean(session.send_command(".effmach", timeout=timeout))).lower()
    if "x86" in machine and "x64" not in machine and "amd64" not in machine:
        return 4, False
    if "x64" in machine or "amd64" in machine:
        wow = _clean(session.send_command("lm m wow64cpu", timeout=timeout))
        if any(re.match(r"^[0-9a-f`]+\s+[0-9a-f`]+\s+wow64cpu\b", line.strip(), re.IGNORECASE)
               for line in wow):
            return 8, True
    return 8, False


def triage_threads(session, timeout: int) -> str:
    """Collect, analyze and render in one call."""
    return render(run_triage(session, timeout))


def run_triage(session, timeout: int) -> Triage:
    """Collect and analyze, returning the result for :func:`render` or the crash map.

    Two passes: the first ranks the threads, the second reads variables on the
    frames the ranking picked. Line information is switched off again at the
    end, whatever happens, since a session starts with it off.
    """
    wow64 = False
    try:
        pointer_size, wow64 = _machine(session, timeout)
        data = collect(session, timeout, pointer_size)
        collect_details(session, timeout, data, analyze(data))
        collect_refs(session, timeout, data)
    finally:
        try:
            session.send_command(".lines -d", timeout=timeout)
        except Exception:  # pragma: no cover - the triage's own error is the one to report
            pass
    triage = analyze(data)
    if wow64:
        triage.headline = ((
            "This is a 32-bit process in a 64-bit dump (WOW64): the stacks below show only the "
            "64-bit layer, not your 32-bit code, so grouping and lock analysis say little. Take "
            "the dump with a 32-bit tool instead: C:\\Windows\\SysWOW64\\taskmgr.exe, "
            "or procdump without -64."
        ))
    return triage
