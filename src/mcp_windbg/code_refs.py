"""Who else touches what a failure points at, read from the code itself.

A dump records who owns a critical section only in a full dump, never who
holds an SRW lock, and never who is meant to set an event or who just changed
a global. The code knows: every instruction that takes that lock, sets that
event or stores to that global names its address. This module finds those
instructions with the debugger's disassembly search (``#``), groups them by
function, and says which threads are inside those functions right now. From
that it answers the questions a stack alone cannot:

- a crash read a null pointer from a global: which function stores to it, and
  is a thread inside that function now (a race)?
- threads wait for a lock: which functions take it, and does one of them never
  release it (an orphaned lock)?
- a thread waits on an event or a handle: which function sets it, and where is
  the thread that would run that code?

Those answers become edges of a wait graph (waiter -> thread that could
release it), and a cycle in that graph is a deadlock even when it runs through
SRW locks and events, which `!locks` cannot see.

Every command is a plain function of what was read before, so the whole
pipeline runs twice: once against the debugger (recording each command's
output) and once in :func:`analyze` against the recording, with no debugger.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

#: Objects followed per triage, and instructions read per object.
MAX_TARGETS = 6
MAX_HITS = 24
#: Blocked groups whose wait is decoded from the code before the call.
MAX_WAIT_GROUPS = 12
#: Modules larger than this are not searched: the disassembly search reads
#: every byte of the image and would take minutes on a large one.
MAX_SEARCH_BYTES = 24 * 1024 * 1024

_REF_MARKER = "@@triage_ref"

_ADDR = r"(?:[0-9a-f]{8}`[0-9a-f]{8}|[0-9a-f]{8,16})"
_INSTR = re.compile(rf"^({_ADDR})\s+[0-9a-f]+\s+([a-z][\w.]*)\s*(.*)$", re.IGNORECASE)
_MEMREF = re.compile(rf"\[([^\[\]()]*?)\s*\(({_ADDR})\)\]", re.IGNORECASE)
_HEADER = re.compile(r"^(\S+?)(?:\s+\[.*\])?:\s*$")
_DIRECT_CALL = re.compile(rf"^(\S+)\s+\(({_ADDR})\)$", re.IGNORECASE)
_FNENT_BEGIN = re.compile(r"BeginAddress\s*=\s*([0-9a-f`]+)", re.IGNORECASE)
_FNENT_END = re.compile(r"EndAddress\s*=\s*([0-9a-f`]+)", re.IGNORECASE)
_DPS = re.compile(rf"^{_ADDR}\s+{_ADDR}\s+(\S+)", re.IGNORECASE)
_MODULE_RANGE = re.compile(rf"^({_ADDR})\s+({_ADDR})\s+(\S+)", re.IGNORECASE)
_OFFSET_FRAME = re.compile(r"^([^!+\s]+)\+0x([0-9a-f]+)$", re.IGNORECASE)

#: What a call does to the object passed to it, by normalized API name.
_API = {
    "entercriticalsection": "enter", "tryentercriticalsection": "enter",
    "leavecriticalsection": "leave",
    "acquiresrwlockexclusive": "acquire", "acquiresrwlockshared": "acquire",
    "tryacquiresrwlockexclusive": "acquire", "tryacquiresrwlockshared": "acquire",
    "releasesrwlockexclusive": "release", "releasesrwlockshared": "release",
    "initializecriticalsection": "init", "initializecriticalsectionandspincount": "init",
    "initializecriticalsectionex": "init", "initializesrwlock": "init",
    "deletecriticalsection": "init",
    "waitforsingleobject": "wait", "waitformultipleobjects": "wait",
    "signalobjectandwait": "wait", "msgwaitformultipleobjects": "wait",
    "setevent": "signal", "pulseevent": "signal", "releasemutex": "signal",
    "releasesemaphore": "signal",
    "createevent": "create", "createeventw": "create", "createeventa": "create",
    "createmutex": "create", "createmutexw": "create", "createsemaphorew": "create",
    "closehandle": "close",
}
_KIND_BY_ACTION = {"enter": "critical section", "leave": "critical section",
                   "acquire": "SRW lock", "release": "SRW lock",
                   "wait": "handle", "signal": "handle"}


def _norm(address: str) -> int:
    return int(address.replace("`", ""), 16)


def api_name(symbol: str) -> str:
    """`kernel32!_imp_EnterCriticalSection` -> `entercriticalsection`."""
    name = symbol.split("!", 1)[-1].lower()
    for prefix in ("__imp_", "_imp_", "__imp__", "_imp__"):
        if name.startswith(prefix):
            name = name[len(prefix):]
    name = name.split("@", 1)[0]
    if name.endswith("stub"):
        name = name[:-4]
    if name.startswith("rtl") and name[3:] in _API:
        name = name[3:]
    if name not in _API and name.endswith("ex") and name[:-2] in _API:
        name = name[:-2]
    return name


@dataclass
class Instruction:
    address: int
    mnemonic: str
    operands: str
    function: Optional[str] = None   # from the debugger's symbol header, offset dropped

    @property
    def memrefs(self) -> List[Tuple[str, int]]:
        return [(m.group(1).strip(), _norm(m.group(2))) for m in _MEMREF.finditer(self.operands)]


def parse_instructions(lines: Sequence[str]) -> List[Instruction]:
    out: List[Instruction] = []
    function = None
    for raw in lines:
        line = raw.strip()
        header = _HEADER.match(line)
        if header and not _INSTR.match(line):
            function = re.sub(r"\+0x[0-9a-f]+$", "", header.group(1), flags=re.IGNORECASE)
            continue
        m = _INSTR.match(line)
        if m:
            out.append(Instruction(_norm(m.group(1)), m.group(2).lower(), m.group(3).strip(), function))
    return out


def _split(lines: Sequence[str]) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {}
    current = None
    for raw in lines:
        line = raw.strip()
        if _REF_MARKER in line:
            rest = line.split(_REF_MARKER, 1)[1].split()
            current = rest[0] if rest else None
            if current is not None:
                out[current] = []
            continue
        if current is not None:
            out[current].append(line)
    return out


@dataclass
class Module:
    name: str
    start: int
    end: int


def parse_module_ranges(lines: Sequence[str]) -> List[Module]:
    out = []
    for raw in lines:
        m = _MODULE_RANGE.match(raw.strip())
        if m and not raw.strip().lower().startswith("start"):
            out.append(Module(m.group(3), _norm(m.group(1)), _norm(m.group(2))))
    return out


@dataclass
class Target:
    address: int
    label: str            # symbol as the code names it, or module+offset
    kind: str             # "pointer", "critical section", "SRW lock", "handle"
    why: str
    waiters: List[int] = field(default_factory=list)


@dataclass
class Toucher:
    function: str
    actions: List[str] = field(default_factory=list)   # e.g. "enter", "write 0", "write", "read"
    threads: List[int] = field(default_factory=list)


@dataclass
class TargetReport:
    target: Target
    touchers: List[Toucher]
    searched: bool          # False when no module could be searched
    facts: List[str] = field(default_factory=list)
    holders: List[int] = field(default_factory=list)   # threads that could release it


@dataclass
class RefsResult:
    reports: List[TargetReport] = field(default_factory=list)
    #: waiter thread -> (object label, kind, threads that could release it)
    edges: Dict[int, List[Tuple[str, str, List[int]]]] = field(default_factory=dict)
    cycles: List[List[int]] = field(default_factory=list)


#: The view of a thread this module needs: index, frames (as `kn` names them,
#: with offset), and whether its group waits.
@dataclass
class ThreadView:
    index: int
    sites: List[str]
    state: str


def _call_target(instr: Instruction) -> Optional[str]:
    """Symbol a call goes to, or the IAT slot address as text when unnamed."""
    if instr.mnemonic != "call":
        return None
    refs = instr.memrefs
    if refs:
        symbol, address = refs[0]
        if "!" in symbol and "+0x" not in symbol:
            return symbol
        return f"@{address:x}"
    m = _DIRECT_CALL.match(instr.operands)
    if m:
        return m.group(1)
    return None


def _writes_register(instr: Instruction, registers: Sequence[str]) -> bool:
    first = instr.operands.split(",", 1)[0].strip().lower()
    return first in registers


_ARG0 = ("rcx", "ecx")


def decode_wait(instrs: Sequence[Instruction], resolve: Callable[[str], str]) -> Optional[Tuple[str, int, str, str]]:
    """(api, object address, object label, how passed) for the call ending `ub` output.

    Looks at the last call and the last instruction before it that loads the
    first argument: `lea rcx,[obj]` passes the object's address (a lock),
    `mov rcx,[global]` passes a value kept in a global (a handle), and on x86
    `push offset obj` / `push dword ptr [global]`.
    """
    calls = [i for i, ins in enumerate(instrs) if ins.mnemonic == "call"]
    if not calls:
        return None
    last = calls[-1]
    target = _call_target(instrs[last])
    if target is None:
        return None
    api = api_name(resolve(target))
    if api not in _API:
        return None
    for ins in reversed(instrs[:last]):
        refs = ins.memrefs
        if ins.mnemonic == "lea" and _writes_register(ins, _ARG0) and refs:
            return api, refs[0][1], refs[0][0], "address"
        if ins.mnemonic == "mov" and _writes_register(ins, _ARG0) and refs:
            return api, refs[0][1], refs[0][0], "value"
        if ins.mnemonic == "push" and refs:
            how = "address" if "offset" in ins.operands.lower() else "value"
            return api, refs[0][1], refs[0][0], how
        if _writes_register(ins, _ARG0):
            return None
    return None


def _base_register(operands: str) -> Optional[str]:
    """`dword ptr [rax+24h]` -> `rax`; None for a global operand."""
    m = re.search(r"\[([a-z0-9]+)(?:[+\-*\]])", operands, re.IGNORECASE)
    if not m:
        return None
    reg = m.group(1).lower()
    return reg if re.fullmatch(r"[re]?[a-z]{2}|r\d+d?", reg) else None


_REG_FAMILY = {
    "rax": ("rax", "eax"), "rbx": ("rbx", "ebx"), "rcx": ("rcx", "ecx"), "rdx": ("rdx", "edx"),
    "rsi": ("rsi", "esi"), "rdi": ("rdi", "edi"), "rbp": ("rbp", "ebp"),
}


def decode_fault_load(before: Sequence[Instruction], at: Sequence[Instruction]) -> Optional[Tuple[int, str]]:
    """The global the faulting instruction's pointer was loaded from, if any."""
    if not at:
        return None
    reg = _base_register(at[0].operands)
    if reg is None:
        return None
    family = _REG_FAMILY.get(reg, (reg,))
    for ins in reversed(before):
        if _writes_register(ins, family):
            refs = ins.memrefs
            if ins.mnemonic == "mov" and refs:
                return refs[0][1], refs[0][0]
            return None
    return None


def _classify_hit(hit: Instruction, after: Sequence[Instruction], address: int,
                  resolve: Callable[[str], str]) -> str:
    first, _, second = hit.operands.partition(",")
    first_refs = [a for _, a in (
        (m.group(1), _norm(m.group(2))) for m in _MEMREF.finditer(first))]
    if address in first_refs and hit.mnemonic in ("mov", "and", "or", "xchg", "add", "sub", "inc", "dec", "movups", "movaps", "movdqu", "movq"):
        value = second.strip().lower()
        if hit.mnemonic == "and" and value in ("0", "0h"):
            return "write 0"
        if hit.mnemonic == "mov" and value in ("0", "0h"):
            return "write 0"
        return "write"
    for ins in after:
        if ins.mnemonic == "call":
            target = _call_target(ins)
            api = api_name(resolve(target)) if target else ""
            action = _API.get(api)
            if action:
                return action
            break
    return "read"


def _frame_offset(site: str) -> Optional[Tuple[str, int]]:
    m = _OFFSET_FRAME.match(site.strip())
    if not m:
        return None
    return m.group(1).lower(), int(m.group(2), 16)


def _strip_offset(site: str) -> str:
    return re.sub(r"\+0x[0-9a-f]+$", "", site.strip(), flags=re.IGNORECASE)


def run_pipeline(run: Callable[[str], List[str]], *, threads: Sequence[ThreadView],
                 user_modules: Sequence[str], module_lines: Sequence[str],
                 fault_site: Optional[str], event_index: Optional[int],
                 waits_owner: Dict[int, Tuple[str, Optional[int]]]) -> RefsResult:
    """Decode waits, search the code for each object, and build the wait graph.

    ``waits_owner`` carries what `!locks` proved: waiter -> (section address,
    owner thread index or None).
    """
    user = {m.lower() for m in user_modules}
    modules = [m for m in parse_module_ranges(module_lines) if m.name.lower() in user]
    iat_cache: Dict[str, str] = {}

    def resolve(target: str) -> str:
        if not target.startswith("@"):
            return target
        if target not in iat_cache:
            lines = run(f"dps {target[1:]} L1")
            name = ""
            for line in lines:
                m = _DPS.match(line.strip())
                if m:
                    name = m.group(1)
                    break
            iat_cache[target] = name
        return iat_cache[target]

    def in_user(site: str) -> bool:
        return site.split("!", 1)[0].split("+", 1)[0].lower() in user

    targets: Dict[int, Target] = {}

    # 1. A crash through a pointer that came from a global.
    if fault_site and in_user(fault_site):
        before = parse_instructions(run(f"ub {fault_site} L8"))
        at = parse_instructions(run(f"u {fault_site} L1"))
        loaded = decode_fault_load(before, at)
        if loaded:
            address, label = loaded
            targets[address] = Target(
                address, label or f"{address:x}", "pointer",
                "the pointer the faulting instruction read through",
                [event_index] if event_index is not None else [])

    # 2. What each blocked group waits for, from the code before its call.
    groups: Dict[Tuple[str, ...], List[ThreadView]] = {}
    for t in threads:
        if t.state in ("cs_wait", "srw_wait", "wait", "cv_wait") and t.index != event_index:
            groups.setdefault(tuple(t.sites), []).append(t)
    decoded: Dict[int, Tuple[str, int, str, str]] = {}
    for sites, members in list(groups.items())[:MAX_WAIT_GROUPS]:
        site = next((s for s in sites if in_user(s)), None)
        if site is None:
            continue
        wait = decode_wait(parse_instructions(run(f"ub {site} L6")), resolve)
        if wait is None:
            continue
        api, address, label, how = wait
        action = _API[api]
        kind = _KIND_BY_ACTION.get(action)
        if kind is None or (action == "wait" and how != "value"):
            continue
        for t in members:
            decoded[t.index] = wait
        target = targets.get(address)
        if target is None:
            target = targets[address] = Target(
                address, label or f"{address:x}", kind,
                f"the {kind} these threads wait for" if kind != "handle"
                else "the handle these threads wait on (kept in this variable)")
        target.waiters.extend(t.index for t in members)

    # 3. Search each user module for every instruction naming the object.
    reports: List[TargetReport] = []
    searchable = [m for m in modules if 0 < m.end - m.start <= MAX_SEARCH_BYTES]
    ordered = sorted(targets.values(), key=lambda t: (t.kind != "pointer", -len(t.waiters)))
    for target in ordered[:MAX_TARGETS]:
        low = f"{target.address:016x}"[-8:]
        hits: List[Instruction] = []
        for module in searchable:
            found = parse_instructions(run(f"# *{low}* {module.start:x} L?{module.end - module.start:x}"))
            hits.extend(h for h in found if target.address in [a for _, a in h.memrefs])
        hits = hits[:MAX_HITS]
        detail = {}
        if hits:
            command = "; ".join(
                f".echo {_REF_MARKER} u{n}; u {h.address:x} L5; .echo {_REF_MARKER} f{n}; .fnent {h.address:x}"
                for n, h in enumerate(hits))
            detail = _split(run(command))
        by_function: Dict[str, Toucher] = {}
        ranges: Dict[str, Tuple[int, int]] = {}
        for n, hit in enumerate(hits):
            after = parse_instructions(detail.get(f"u{n}", []))[1:]
            action = _classify_hit(hit, after, target.address, resolve)
            module = next((m for m in modules if m.start <= hit.address < m.end), None)
            begin = end = None
            for line in detail.get(f"f{n}", []):
                b = _FNENT_BEGIN.search(line)
                e = _FNENT_END.search(line)
                if b:
                    begin = _norm(b.group(1))
                if e:
                    end = _norm(e.group(1))
            name = hit.function if hit.function and "!" in hit.function else None
            if name is None:
                name = (f"{module.name}+0x{begin:x}" if module and begin is not None
                        else hit.function or f"{hit.address:x}")
            toucher = by_function.setdefault(name, Toucher(name))
            if action not in toucher.actions:
                toucher.actions.append(action)
            if module and begin is not None and end is not None:
                ranges[name] = (begin, end)

        # Threads inside each function now.
        for name, toucher in by_function.items():
            for t in threads:
                for site in t.sites:
                    if "!" in site and _strip_offset(site).lower() == name.lower():
                        toucher.threads.append(t.index)
                        break
                    off = _frame_offset(site)
                    if off and name in ranges and off[0] == name.split("+", 1)[0].lower():
                        begin, end = ranges[name]
                        if begin <= off[1] < end:
                            toucher.threads.append(t.index)
                            break

        report = TargetReport(target, list(by_function.values()), bool(searchable))
        _explain(report, decoded, event_index, waits_owner)
        reports.append(report)

    result = RefsResult(reports=reports)
    for report in reports:
        for waiter in report.target.waiters:
            if waiter == event_index:
                continue
            holders = [h for h in report.holders if h != waiter]
            owner = waits_owner.get(waiter)
            if owner and _norm(owner[0]) == report.target.address and owner[1] is not None:
                holders = [owner[1]]
            if holders:
                result.edges.setdefault(waiter, []).append(
                    (report.target.label, report.target.kind, holders))
    # Proven critical section owners join the graph too.
    for waiter, (address, owner) in waits_owner.items():
        if owner is None or waiter in result.edges and any(
                o == [owner] for _, _, o in result.edges[waiter]):
            continue
        if not any(_norm(address) == r.target.address for r in reports):
            result.edges.setdefault(waiter, []).append((address, "critical section", [owner]))
    result.cycles = find_cycles({w: [h for _, _, hs in e for h in hs] for w, e in result.edges.items()})
    return result


def _explain(report: TargetReport, decoded, event_index, waits_owner) -> None:
    target = report.target
    waiters = set(target.waiters)
    facts = report.facts
    if target.kind == "pointer":
        writers = [t for t in report.touchers if any(a.startswith("write") for a in t.actions)]
        for w in writers:
            inside = [i for i in w.threads if i != event_index]
            zero = "stores 0 (null) to it" if "write 0" in w.actions else "stores to it"
            where = (f"; thread{'s' if len(inside) > 1 else ''} {', '.join(map(str, inside))} "
                     f"{'are' if len(inside) > 1 else 'is'} inside it now, so it can change the "
                     f"pointer while another thread reads it (a race)") if inside else ""
            facts.append(f"{w.function} {zero}{where}.")
            report.holders.extend(inside)
        if report.touchers and not writers:
            facts.append("No instruction in your modules stores to it directly; it may be set "
                         "through a pointer or by another module.")
        return
    acquire = "enter" if target.kind == "critical section" else "acquire"
    release = "leave" if target.kind == "critical section" else "release"
    if target.kind in ("critical section", "SRW lock"):
        for t in report.touchers:
            if acquire in t.actions and release not in t.actions:
                facts.append(f"{t.function} takes it and has no matching release in the same "
                             "function: it returns holding the lock (or releases it elsewhere).")
        candidates = []
        for t in report.touchers:
            if acquire in t.actions:
                for i in t.threads:
                    if i not in waiters:
                        candidates.append(i)
        candidates = sorted(set(candidates))
        report.holders.extend(candidates)
        if candidates:
            facts.append(f"Thread{'s' if len(candidates) > 1 else ''} {', '.join(map(str, candidates))} "
                         f"{'are' if len(candidates) > 1 else 'is'} inside a function that takes it "
                         "and not waiting for it: the likely holder.")
        elif report.touchers:
            leaky = [t.function for t in report.touchers if acquire in t.actions and release not in t.actions]
            facts.append("No live thread is inside a function that takes it, other than its waiters"
                         + (f": the holder most likely ran {', '.join(leaky)} and exited or returned "
                            "without releasing it (an orphaned lock)." if leaky else "."))
        return
    if target.kind == "handle":
        signalers = [t for t in report.touchers if "signal" in t.actions]
        for s in signalers:
            inside = [i for i in s.threads if i not in waiters]
            report.holders.extend(inside)
            facts.append(f"It is signaled in {s.function}"
                         + (f"; thread{'s' if len(inside) > 1 else ''} {', '.join(map(str, inside))} "
                            f"{'are' if len(inside) > 1 else 'is'} inside it and would signal it if "
                            "it got that far." if inside else
                            "; no thread is inside that function now."))
        if report.touchers and not signalers:
            facts.append("No function in your modules signals it by this variable.")


def find_cycles(edges: Dict[int, List[int]]) -> List[List[int]]:
    cycles: List[List[int]] = []

    def visit(node: int, path: List[int]) -> None:
        for nxt in edges.get(node, []):
            if nxt in path:
                cycle = path[path.index(nxt):]
                if len(cycle) > 1 and not any(set(cycle) == set(c) for c in cycles):
                    cycles.append(cycle)
            elif len(path) < 8:
                visit(nxt, path + [nxt])

    for start in sorted(edges):
        visit(start, [start])
    return cycles
