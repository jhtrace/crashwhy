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
- a short list of next commands.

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

#: Frames read per thread. Deep enough to reach the thread's entry point on
#: almost every stack, short enough that a batch of threads stays far below the
#: session's retained-output cap.
STACK_DEPTH = 48

#: Threads read per debugger command. Each thread costs at most
#: STACK_DEPTH + 3 lines, so a batch stays well inside MAX_RETAINED_LINES.
BATCH_SIZE = 30

#: Groups listed in full before the rest are summarized in one line each.
MAX_DETAILED_GROUPS = 12

#: Frames shown for a group's representative stack.
MAX_SHOWN_FRAMES = 14

_BATCH_MARKER = "@@triage_thread"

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
_ILLEGAL = re.compile(r"\^\s*\w[\w ]* error in '|Illegal thread", re.IGNORECASE)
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


# --- Analysis result -------------------------------------------------------------

@dataclass
class ThreadInfo:
    index: int
    pid: str
    tid: str
    frozen: bool = False
    name: str = ""
    frames: List[str] = field(default_factory=list)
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


@dataclass
class Triage:
    thread_count: int
    event_thread: Optional[ThreadInfo]
    event_description: str
    event_code: Optional[str]
    exception_frames: List[str]
    groups: List[Group]
    critical_sections: List[CriticalSection]
    waits_for: Dict[int, CriticalSection]
    deadlocks: List[List[int]]
    user_modules: List[str]
    warnings: List[str]
    next_commands: List[str]


# --- Collection ----------------------------------------------------------------

def collect(session, timeout: int) -> TriageInput:
    """Run the debugger commands the triage needs and return their raw output.

    Nothing here changes what the session points at: stacks are read with
    thread-qualified commands (``~N kc``), and the exception context that
    ``.ecxr`` selects is reset with ``.cxr`` straight after.
    """
    send = lambda command: session.send_command(command, timeout=timeout)  # noqa: E731

    threads = send("~")
    last_event = send(".lastevent")
    indexes = [t.index for t in parse_threads(threads)]

    stacks: List[str] = []
    for start in range(0, len(indexes), BATCH_SIZE):
        batch = indexes[start:start + BATCH_SIZE]
        command = "; ".join(f".echo {_BATCH_MARKER} {i}; ~{i} kc {STACK_DEPTH}" for i in batch)
        stacks.extend(send(command))

    exception_stack: List[str] = []
    ecxr = send(".ecxr")
    if not any("exception context" in line.lower() for line in ecxr):
        exception_stack = send(f"kc {STACK_DEPTH}")
        send(".cxr")

    locks = send("!locks")
    modules = send("lmf")
    runaway = send("!runaway 1")

    # A thread entering a critical section does not say which one in `kc`. The
    # section's address is the first argument of the enter routine and is
    # usually still in its home slot, which `kv` prints; it is only trusted
    # below when it matches a section `!locks` reported as held.
    parsed = parse_stacks(stacks)
    waiting = [i for i, frames in parsed.items() if _is_critical_section_wait(frames)]
    lock_waits: Dict[int, List[str]] = {}
    for start in range(0, len(waiting), BATCH_SIZE):
        batch = waiting[start:start + BATCH_SIZE]
        command = "; ".join(f".echo {_BATCH_MARKER} {i}; ~{i} kv 8" for i in batch)
        lock_waits.update(_split_batches(send(command)))

    return TriageInput(
        threads=threads, last_event=last_event, stacks=stacks,
        exception_stack=exception_stack, locks=locks, modules=modules,
        runaway=runaway, lock_waits=lock_waits,
    )


# --- Parsing ----------------------------------------------------------------------

def _clean(lines: Iterable[str]) -> List[str]:
    """Drop the echoed prompt prefix and blank lines."""
    out = []
    for line in lines:
        line = _PROMPT.sub("", line.rstrip())
        if line.strip():
            out.append(line)
    return out


def parse_threads(lines: Sequence[str]) -> List[ThreadInfo]:
    threads = []
    for line in _clean(lines):
        m = _THREAD_LINE.match(line)
        if not m:
            continue
        _, index, pid, tid, _, frozen, rest = m.groups()
        name = rest.strip().strip('"') if rest else ""
        threads.append(ThreadInfo(
            index=int(index), pid=pid.lower(), tid=tid.lower(),
            frozen=frozen.lower() == "frozen", name=name,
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


def _frame(line: str) -> Optional[str]:
    """Normalize one ``kc`` line to a frame, or None for anything else.

    Frame text can hold spaces (C++ templates, `anonymous namespace'), so lines
    are rejected by what the debugger's own messages start with, not by shape.
    """
    text = line.strip()
    if not text or text.startswith(_NOISE) or _BATCH_MARKER in text or _ILLEGAL.search(text):
        return None
    text = _PERF_SUFFIX.sub("", text)
    return _OFFSET.sub("", text)


def _split_batches(lines: Sequence[str]) -> Dict[int, List[str]]:
    """Split a batched command's output on the per-thread .echo markers."""
    out: Dict[int, List[str]] = {}
    current: Optional[int] = None
    for line in _clean(lines):
        if _BATCH_MARKER in line:
            try:
                current = int(line.split(_BATCH_MARKER, 1)[1].split()[0])
            except (IndexError, ValueError):
                current = None
            else:
                out[current] = []
            continue
        if current is not None:
            out[current].append(line)
    return out


def parse_stacks(lines: Sequence[str]) -> Dict[int, List[str]]:
    """Frames per thread index, from the batched ``~N kc`` output."""
    stacks = {}
    for index, body in _split_batches(lines).items():
        stacks[index] = [f for f in (_frame(line) for line in body) if f]
    return stacks


def parse_frames(lines: Sequence[str]) -> List[str]:
    """Frames from a single ``kc`` output."""
    return [f for f in (_frame(line) for line in _clean(lines)) if f]


def parse_locks(lines: Sequence[str]) -> Tuple[List[CriticalSection], Optional[str]]:
    """Held critical sections from ``!locks``, and an error when it could not run."""
    cleaned = _clean(lines)
    for line in cleaned:
        lowered = line.lower()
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


def parse_modules(lines: Sequence[str]) -> Dict[str, str]:
    """Module name (as the debugger spells it) -> image path, from ``lmf``."""
    modules = {}
    for line in _clean(lines):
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


def analyze(data: TriageInput) -> Triage:
    threads = parse_threads(data.threads)
    by_index = {t.index: t for t in threads}
    by_tid = {t.tid: t for t in threads}
    warnings: List[str] = []

    stacks = parse_stacks(data.stacks)
    for index, frames in stacks.items():
        if index in by_index:
            by_index[index].frames = frames
    for index, ms in parse_runaway(data.runaway).items():
        if index in by_index:
            by_index[index].user_ms = ms

    modules = parse_modules(data.modules)
    user_modules = sorted(
        (name for name, path in modules.items()
         if not _is_system_path(path) and not name.lower().startswith(_RUNTIME_PREFIXES)),
        key=str.lower,
    )
    user_set = {name.lower() for name in user_modules}

    def is_user(frame: str) -> bool:
        return _module(frame) in user_set

    unsymbolized = sorted({
        f for t in threads for f in t.frames
        if "!" not in f and not f.startswith("0x") and f.lower() in user_set
    } | {
        f for f in parse_frames(data.exception_stack)
        if "!" not in f and not f.startswith("0x") and f.lower() in user_set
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
    exception_frames = parse_frames(data.exception_stack)
    if event_thread is not None and not exception_frames and event_code in (None, "80000003"):
        # A dump taken by a tool, a watchdog or the process itself records the
        # break that took it as the last event. That thread is not the problem.
        warnings.append(
            f"No exception in this dump: the last event is a break on thread "
            f"{event_thread.index}, which is usually just the thread or tool that "
            f"wrote the dump. Treating it as a hang or snapshot dump."
        )
        dump_writer = event_thread.index
        event_thread = None
    else:
        dump_writer = None

    # Locks.
    sections, locks_error = parse_locks(data.locks)
    if locks_error:
        warnings.append(locks_error + "; lock owners and deadlocks are not reported. "
                        "Add the Microsoft symbol server to the symbol path.")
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

    deadlocks = _find_cycles(waits_for, owner_index)
    in_deadlock = {i for cycle in deadlocks for i in cycle}
    owners = set(owner_index.values())
    srw_waiters = any(classify(t.frames, is_user)[0] == "srw_wait" for t in threads)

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
        candidate_holder = (
            srw_waiters and has_user and state in ("wait", "cv_wait", "syscall", "iocp_wait")
        )
        if candidate_holder:
            score = max(score, 45)
        if thread.index in owners:
            score = max(score, 70)
        if thread.index in in_deadlock:
            score = 95
        if event_thread is not None and thread.index == event_thread.index:
            score = 100
        key = (
            ("event",) if score == 100 else
            ("deadlock", thread.index) if thread.index in in_deadlock else
            ("owner", thread.index) if thread.index in owners else
            ("stack", tuple(thread.frames))
        )
        group = groups.get(key)
        if group is None:
            group = groups[key] = Group(state=state, label=label, score=score, threads=[], frames=thread.frames)
            if candidate_holder:
                group.notes.append(
                    "blocked with your code on the stack while other threads wait for an SRW "
                    "lock: a candidate holder, if this code takes that lock"
                )
        group.threads.append(thread)

    ordered = sorted(groups.values(), key=lambda g: (-g.score, -len(g.threads), g.threads[0].index))
    for group in ordered:
        _annotate(group, waits_for, held, owner_index, by_index, in_deadlock)

    next_commands = _next_commands(event_thread, exception_frames, ordered, held, owner_index, waits_for)

    return Triage(
        thread_count=len(threads), event_thread=event_thread,
        event_description=event_description, event_code=event_code,
        exception_frames=exception_frames, groups=ordered, critical_sections=sections,
        waits_for=waits_for, deadlocks=deadlocks, user_modules=user_modules,
        warnings=warnings, next_commands=next_commands,
    )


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


def _annotate(group, waits_for, held, owner_index, by_index, in_deadlock) -> None:
    for thread in group.threads:
        owned = [s for s in held.values() if owner_index.get(s.address) == thread.index]
        for section in owned:
            group.notes.append(f"thread {thread.index} owns critical section {section.name}")
        section = waits_for.get(thread.index)
        if section is not None:
            owner = owner_index.get(section.address)
            who = f"thread {owner}" if owner is not None else f"OS thread {section.owner_tid}, not in this process's thread list"
            group.notes.append(f"thread {thread.index} waits for {section.name}, owned by {who}")
        if thread.index in in_deadlock:
            group.notes.append(f"thread {thread.index} is part of the deadlock above")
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
            commands.append(f"`.ecxr; kP` - the faulting thread {event_thread.index}'s stack with parameters")
        else:
            commands.append(f"`~{event_thread.index}s; kP` - the event thread's stack with parameters")
    for section in held.values():
        owner = owner_index.get(section.address)
        if owner is not None:
            commands.append(f"`!cs -s {section.address}` - {section.name} and its owner, thread {owner}")
    for group in groups:
        if group.score >= 40 and group.score < 100 and len(commands) < 8:
            first = group.threads[0].index
            commands.append(f"`~{first}s; kP` - {group.label} (thread {first})")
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


def _render_frames(frames: Sequence[str], is_user, limit: int = MAX_SHOWN_FRAMES) -> List[str]:
    lines = []
    shown = list(frames[:limit])
    for frame in shown:
        marker = "  > " if is_user(frame) else "    "
        lines.append(marker + frame)
    if len(frames) > limit:
        lines.append(f"    ... {len(frames) - limit} more frames")
    return lines


def _first_user(frames: Sequence[str], is_user) -> Optional[str]:
    return next((f for f in frames if is_user(f)), None)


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
        out.append("Your modules (frames marked `>`): " + ", ".join(triage.user_modules))
    out.append("")

    if triage.event_thread is not None:
        t = triage.event_thread
        code = f" ({triage.event_code})" if triage.event_code else ""
        out.append(f"### Event: {triage.event_description or 'last event'}{code} on thread {t.index} (tid {t.tid})")
        if triage.exception_frames:
            out.append("Stack at the exception (`.ecxr`):")
            out.extend(_render_frames(triage.exception_frames, is_user))
        elif t.frames:
            out.append("Stack:")
            out.extend(_render_frames(t.frames, is_user))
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

    out.append("### Threads worth a look, most suspicious first")
    detailed = [g for g in interesting if not (triage.event_thread and g.score == 100)]
    if not detailed:
        out.append("None beyond the event thread: every other thread is idle.")
    for n, group in enumerate(detailed[:MAX_DETAILED_GROUPS], 1):
        ids = _ranges(t.index for t in group.threads)
        count = len(group.threads)
        noun = "thread" if count == 1 else "threads"
        cpu = [t.user_ms for t in group.threads if t.user_ms]
        cpu_note = f", {max(cpu):.0f} ms user CPU" if cpu else ""
        out.append(f"{n}. {count} {noun} ({ids}): {group.label}{cpu_note}")
        for note in group.notes:
            out.append(f"   - {note}")
        out.extend("  " + line for line in _render_frames(group.frames, is_user))
    rest = detailed[MAX_DETAILED_GROUPS:]
    if rest:
        out.append(f"... and {len(rest)} more groups:")
        for group in rest:
            where = _first_user(group.frames, is_user) or (group.frames[0] if group.frames else "?")
            out.append(f"- {len(group.threads)} x {group.label} at {where} ({_ranges(t.index for t in group.threads)})")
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


def triage_threads(session, timeout: int) -> str:
    """Collect, analyze and render in one call."""
    return render(analyze(collect(session, timeout)))
