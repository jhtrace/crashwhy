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
_INSTR = re.compile(rf"^(?:\d+\s+)?({_ADDR})\s+[0-9a-f]+\s+([a-z][\w.]*)\s*(.*)$", re.IGNORECASE)
_MEMREF = re.compile(rf"\[([^\[\]()]*?)\s*\(({_ADDR})\)\]", re.IGNORECASE)
_HEADER = re.compile(r"^(\S+?)(?:\s+\[(?:(.*) @ (\d+)|.*)\])?:\s*$")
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
    "free": "free", "free_base": "free", "_free_base": "free", "heapfree": "free",
    "rtlfreeheap": "free", "virtualfree": "free", "localfree": "free", "globalfree": "free",
    "operator delete": "free", "operator delete[]": "free",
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
    source: Optional[str] = None     # "file:line" from that header, with line numbers on

    @property
    def memrefs(self) -> List[Tuple[str, int]]:
        return [(m.group(1).strip(), _norm(m.group(2))) for m in _MEMREF.finditer(self.operands)]


def parse_instructions(lines: Sequence[str]) -> List[Instruction]:
    out: List[Instruction] = []
    function = source = None
    for raw in lines:
        line = raw.strip()
        header = _HEADER.match(line)
        if header and not _INSTR.match(line):
            function = header.group(1)
            source = f"{header.group(2)}:{header.group(3)}" if header.group(2) else None
            if "!" in function:
                function = re.sub(r"\+0x[0-9a-f]+$", "", function, flags=re.IGNORECASE)
            continue
        m = _INSTR.match(line)
        if m:
            out.append(Instruction(_norm(m.group(1)), m.group(2).lower(), m.group(3).strip(), function, source))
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
        if raw.strip().lower().startswith("unloaded modules"):
            break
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
    #: For a heap block: how many bytes of data it holds, when the heap says.
    capacity: Optional[int] = None


@dataclass
class Toucher:
    function: str
    actions: List[str] = field(default_factory=list)   # e.g. "enter", "write 0", "write", "read"
    threads: List[int] = field(default_factory=list)
    #: Functions that call this one, with the threads inside them now.
    callers: List[Tuple[str, List[int]]] = field(default_factory=list)
    start: Optional[int] = None
    #: action -> "file:line" of the first instruction that does it, when known.
    sources: Dict[str, str] = field(default_factory=dict)
    #: caller name -> "file:line" of its call, when known.
    caller_sources: Dict[str, str] = field(default_factory=dict)
    #: action -> (the function called, as the import slot names it, and the
    #: constant arguments set for that call: index 1-4 -> value).
    calls: Dict[str, Tuple[str, Dict[int, int]]] = field(default_factory=dict)


@dataclass
class TargetReport:
    target: Target
    touchers: List[Toucher]
    searched: bool          # False when no module could be searched
    facts: List[str] = field(default_factory=list)
    holders: List[int] = field(default_factory=list)   # threads that could release it
    #: One sentence for the top of the report, set only when the code makes a
    #: specific cause likely; it names the source lines to check.
    summary: Optional[str] = None


@dataclass
class RefsResult:
    reports: List[TargetReport] = field(default_factory=list)
    #: waiter thread -> (object label, kind, threads that could release it)
    edges: Dict[int, List[Tuple[str, str, List[int]]]] = field(default_factory=dict)
    cycles: List[List[int]] = field(default_factory=list)
    #: What the heap says about a corruption it caught, and what was written.
    heap_facts: List[str] = field(default_factory=list)
    #: Pools whose every worker is blocked inside a task, found from the code
    #: when the module has no symbols (see :func:`find_pool_stalls`).
    pools: List["PoolStall"] = field(default_factory=list)
    #: (caller frame, import name, where its slot points) for calls on the
    #: crashing stack whose import was redirected into another product.
    import_hooks: List[Tuple[str, str, str]] = field(default_factory=list)
    #: Causes found outside the objects above (a spin, a changed code image,
    #: a data value followed as a pointer): one sentence each, strongest first.
    notes: List[str] = field(default_factory=list)


@dataclass
class PoolStall:
    threads: List[int]
    dispatch: str           # frame of the loop that calls the task through a pointer
    instruction: str        # that call, as disassembled
    wait_site: str          # innermost frame of your own, where they all wait
    also_waiting: List[int] = field(default_factory=list)   # other threads at the same wait


#: The view of a thread this module needs: index, frames (as `kn` names them,
#: with offset), and whether its group waits.
@dataclass
class ThreadView:
    index: int
    sites: List[str]
    state: str


def _call_target(instr: Instruction) -> Optional[str]:
    """Symbol a call goes to, or `@<slot>` for an import slot the debugger cannot name."""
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

#: The action a waiting thread is in, by its state, for calls through an
#: import slot the dump cannot name (no PDB and no import data in the dump).
_STATE_ACTION = {"cs_wait": "enter", "srw_wait": "acquire", "wait": "wait"}


def _first_argument(instrs: Sequence[Instruction]) -> Optional[Tuple[int, str, str]]:
    """(address, label, how) of what the code loads into the first argument last."""
    for ins in reversed(instrs):
        refs = ins.memrefs
        if ins.mnemonic == "lea" and _writes_register(ins, _ARG0) and refs:
            return refs[0][1], refs[0][0], "address"
        if ins.mnemonic == "mov" and _writes_register(ins, _ARG0) and refs:
            return refs[0][1], refs[0][0], "value"
        if ins.mnemonic == "push" and refs:
            return refs[0][1], refs[0][0], "address" if "offset" in ins.operands.lower() else "value"
        if _writes_register(ins, _ARG0):
            return None
    return None


def decode_wait(instrs: Sequence[Instruction], action_of: Callable[[str], Optional[str]],
                state_action: Optional[str] = None) -> Optional[Tuple[str, int, str, str, Optional[str]]]:
    """(action, object address, object label, how passed, slot) for the call ending `ub` output.

    The last call is the one the thread is in. `lea rcx,[obj]` passes the
    object's address (a lock); `mov rcx,[global]` passes a value kept in a
    global (a handle); on x86, `push offset obj` / `push dword ptr [global]`.
    When the call goes through an import slot nobody can name, the thread's
    own state says what it is doing, and the slot is returned so that other
    calls through it can be named the same way.
    """
    calls = [i for i, ins in enumerate(instrs) if ins.mnemonic == "call"]
    if not calls:
        return None
    last = calls[-1]
    target = _call_target(instrs[last])
    if target is None:
        return None
    action = action_of(target)
    slot = None
    if action is None:
        if not target.startswith("@") or state_action is None:
            return None
        action, slot = state_action, target
    if action not in _KIND_BY_ACTION:
        return None
    arg = _first_argument(instrs[:last])
    if arg is None:
        return None
    return (action,) + arg + (slot,)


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
    """The global the faulting instruction's pointer was loaded from, if any.

    The pointer may come one or two loads away from the global: through the
    object the global points to (its vtable, a field), as a virtual call does.
    """
    found = decode_fault_chain(before, at)
    return (found[0], found[1]) if found else None


def decode_fault_chain(before: Sequence[Instruction], at: Sequence[Instruction]) -> Optional[Tuple[int, str, int]]:
    """(global address, label, loads between the global and the fault)."""
    if not at:
        return None
    reg = _base_register(at[0].operands)
    depth = 0
    remaining = list(before)
    while reg is not None and depth < 3:
        family = _REG_FAMILY.get(reg, (reg,))
        for i in range(len(remaining) - 1, -1, -1):
            ins = remaining[i]
            if not _writes_register(ins, family):
                continue
            if ins.mnemonic != "mov":
                return None
            refs = ins.memrefs
            if refs:
                return refs[0][1], refs[0][0], depth
            reg = _base_register(ins.operands.split(",", 1)[1] if "," in ins.operands else "")
            remaining = remaining[:i]
            depth += 1
            break
        else:
            return None
    return None


_ARGS = (("rcx", "ecx"), ("rdx", "edx"), ("r8", "r8d"), ("r9", "r9d"))


def decode_passed_global(before: Sequence[Instruction]) -> Optional[Tuple[int, str, str]]:
    """A global loaded into an argument register for the call that ends ``before``.

    Returns (address, label, callee) for the first argument, in order, that
    holds a pointer read from a global.
    """
    if not before or before[-1].mnemonic != "call":
        return None
    callee = _call_target(before[-1]) or ""
    if callee.startswith("@"):
        callee = ""
    body = before[:-1]
    for family in _ARGS:
        for ins in reversed(body):
            if _writes_register(ins, family):
                if ins.mnemonic == "mov" and ins.memrefs and "ptr" in ins.operands.lower():
                    address, label = ins.memrefs[0][1], ins.memrefs[0][0]
                    return address, label, callee.split("!", 1)[-1].replace("_imp_", "")
                break
    return None


_WRITES = ("mov", "and", "or", "xchg", "add", "sub", "inc", "dec", "movups", "movaps", "movdqu", "movq")


def _classify_hit(hit: Instruction, after: Sequence[Instruction], address: int,
                  action_of: Callable[[str], Optional[str]]) -> str:
    first, _, second = hit.operands.partition(",")
    first_refs = [_norm(m.group(2)) for m in _MEMREF.finditer(first)]
    if address in first_refs and hit.mnemonic in _WRITES:
        value = second.strip().lower()
        if hit.mnemonic in ("mov", "and") and value in ("0", "0h"):
            return "write 0"
        return "write"
    loads_arg = _writes_register(hit, _ARG0) or hit.mnemonic == "push"
    if loads_arg:
        # `delete p` on a class with a virtual destructor: the object's vtable
        # slot 0 (the deleting destructor) called with 1 in edx.
        vtable = None
        deleting = False
        for ins in after:
            if ins.mnemonic == "mov" and re.fullmatch(r"(\w+),qwordptr\[rcx\]", ins.operands.replace(" ", ""), re.I):
                vtable = ins.operands.split(",", 1)[0].strip().lower()
            elif ins.mnemonic == "mov" and ins.operands.replace(" ", "").lower() == "edx,1":
                deleting = True
            elif ins.mnemonic in ("call", "jmp") and vtable and deleting and \
                    ins.operands.replace(" ", "").lower() == f"qwordptr[{vtable}]":
                return "free"
            elif ins.mnemonic in ("call", "jmp"):
                break
    family = next((f for f in _ARGS if _writes_register(hit, f)), None)
    if family is not None and family != _ARG0:
        # The pointer goes in as a later argument (a destination buffer).
        for ins in after:
            if ins.mnemonic in ("call", "jmp") and _call_target(Instruction(ins.address, "call", ins.operands)):
                target = _call_target(Instruction(ins.address, "call", ins.operands))
                action = action_of(target) if target else None
                if action == "free":
                    return action
                if target and not target.startswith("@"):
                    return "call " + _plain_name(target)
                return "call"
            if _writes_register(ins, family):
                break
    if loads_arg:
        for ins in after:
            if ins.mnemonic in ("call", "jmp") and _call_target(Instruction(ins.address, "call", ins.operands)):
                target = _call_target(Instruction(ins.address, "call", ins.operands))
                action = action_of(target) if target else None
                if action:
                    return action
                if target and not target.startswith("@"):
                    return "call " + _plain_name(target)
                return "call"
            # Pointer arithmetic on the argument keeps it the same object.
            if _writes_register(ins, _ARG0) and not (
                    ins.mnemonic in ("add", "sub", "inc", "dec")
                    or ins.mnemonic == "lea" and re.search(r"\[[re]cx", ins.operands, re.IGNORECASE)):
                break
    return "read"


def _plain_name(symbol: str) -> str:
    name = symbol.split("!", 1)[-1]
    for prefix in ("__imp_", "_imp_"):
        if name.startswith(prefix):
            name = name[len(prefix):]
    return name


_MEM_RELEASE = 0x8000


def call_arguments(instrs: Sequence[Instruction]) -> Dict[int, int]:
    """Constant arguments set before the call that ends ``instrs``: index (1-4) -> value."""
    out: Dict[int, int] = {}
    for n, family in enumerate(_ARGS, 1):
        for ins in reversed(instrs[:-1]):
            if _writes_register(ins, family):
                parts = [p.strip().lower() for p in ins.operands.split(",")]
                if ins.mnemonic == "xor" and len(parts) == 2 and parts[0] == parts[1]:
                    out[n] = 0
                elif ins.mnemonic == "mov":
                    value = ins.operands.split(",", 1)[1].strip().lower()
                    m = re.fullmatch(r"([0-9a-f]+)h?", value)
                    if m:
                        try:
                            out[n] = int(m.group(1), 16) if value.endswith("h") or re.search("[a-f]", value) else int(value, 16)
                        except ValueError:
                            pass
                break
    return out


def _frame_offset(site: str) -> Optional[Tuple[str, int]]:
    m = _OFFSET_FRAME.match(site.strip())
    if not m:
        return None
    return m.group(1).lower(), int(m.group(2), 16)


def _strip_offset(site: str) -> str:
    return re.sub(r"\+0x[0-9a-f]+$", "", site.strip(), flags=re.IGNORECASE)


_SECTION_NAME = re.compile(r"^\s*(\S+)\s+name\s*$", re.IGNORECASE)
_SECTION_SIZE = re.compile(r"^\s*([0-9a-f]+)\s+virtual size\s*$", re.IGNORECASE)
_SECTION_VA = re.compile(r"^\s*([0-9a-f]+)\s+virtual address\s*$", re.IGNORECASE)


def parse_code_sections(lines: Sequence[str]) -> List[Tuple[int, int]]:
    """(rva, size) of each executable section, from `!dh -s`."""
    sections = []
    current: Dict[str, object] = {}

    def finish():
        if current.get("exec") and "va" in current and "size" in current:
            sections.append((current["va"], current["size"]))

    for raw in lines:
        line = raw.rstrip()
        if line.strip().upper().startswith("SECTION HEADER"):
            finish()
            current = {}
            continue
        m = _SECTION_SIZE.match(line)
        if m:
            current["size"] = int(m.group(1), 16)
            continue
        m = _SECTION_VA.match(line)
        if m:
            current["va"] = int(m.group(1), 16)
            continue
        lowered = line.strip().lower()
        if lowered in ("code", "execute read", "execute read write") or lowered.startswith("execute"):
            current["exec"] = True
    finish()
    return sections


_IAT = re.compile(r"^\s*([0-9a-f`]+)\s+Import Address Table\s*$", re.IGNORECASE)
_IMPORT = re.compile(r"^\s*([0-9a-f`]+)\s+[0-9a-f]+\s+(\S+)\s*$", re.IGNORECASE)


def parse_import_slots(lines: Sequence[str], pointer_size: int = 8) -> Dict[int, str]:
    """Import slot address -> imported name, from `!dh -i`."""
    slots: Dict[int, str] = {}
    base = None
    index = 0
    for raw in lines:
        m = _IAT.match(raw)
        if m:
            base, index = _norm(m.group(1)), 0
            continue
        if raw.strip().startswith("_IMAGE_IMPORT_DESCRIPTOR"):
            base = None
            continue
        m = _IMPORT.match(raw)
        if m and base is not None and not raw.strip().lower().endswith(("table", "stamp", "reference")):
            slots[base + index * pointer_size] = m.group(2)
            index += 1
    return slots


_HEAP_FIELD = re.compile(r"^\s*(Heap address|Error address|Error type|Last known valid blocks):\s*(.*)$", re.IGNORECASE)


def parse_heap_error(lines: Sequence[str]) -> Dict[str, str]:
    """The `HEAP ERROR DETECTED` block of `!heap -s`."""
    out: Dict[str, str] = {}
    for raw in lines:
        m = _HEAP_FIELD.match(raw)
        if m:
            out[m.group(1).lower()] = m.group(2).strip()
    before = re.search(r"before\s*-\s*([0-9a-f`]+)", out.get("last known valid blocks", ""), re.IGNORECASE)
    if before:
        out["before"] = before.group(1)
    return out


_DB_LINE = re.compile(r"^[0-9a-f`]+\s+((?:[0-9a-f?]{2}[ -]){15}[0-9a-f?]{2})\s+(.*)$", re.IGNORECASE)


def _db_bytes(lines: Sequence[str]) -> bytes:
    data = bytearray()
    for raw in lines:
        m = _DB_LINE.match(raw.strip())
        if not m:
            continue
        for pair in re.split(r"[ -]", m.group(1)):
            if "?" in pair:
                return bytes(data)
            data.append(int(pair, 16))
    return bytes(data)


def _text_runs(data: bytes, minimum: int = 8) -> List[str]:
    return [m.group(0).decode("ascii") for m in re.finditer(rb"[\x20-\x7e]{%d,}" % minimum, data)]


def _data_sections(lines: Sequence[str]) -> List[Tuple[int, int]]:
    """(rva, size) of each writable, non-code section, from `!dh -s`."""
    sections = []
    current: Dict[str, object] = {}

    def finish():
        if current.get("write") and not current.get("exec") and "va" in current and "size" in current:
            sections.append((current["va"], current["size"]))

    for raw in lines:
        line = raw.rstrip()
        if line.strip().upper().startswith("SECTION HEADER"):
            finish()
            current = {}
            continue
        m = _SECTION_SIZE.match(line)
        if m:
            current["size"] = int(m.group(1), 16)
            continue
        m = _SECTION_VA.match(line)
        if m:
            current["va"] = int(m.group(1), 16)
            continue
        lowered = line.strip().lower()
        if lowered.startswith("execute") or lowered == "code":
            current["exec"] = True
        if "write" in lowered:
            current["write"] = True
    finish()
    return sections


#: Bytes of a module's writable data scanned for pointers into a damaged heap block.
MAX_DATA_SCAN = 0x10000


def run_pipeline(run: Callable[[str], List[str]], *, threads: Sequence[ThreadView],
                 user_modules: Sequence[str], module_lines: Sequence[str],
                 fault_site: Optional[str], event_index: Optional[int],
                 waits_owner: Dict[int, Tuple[str, Optional[int]]],
                 heap_error: bool = False, pointer_size: int = 8,
                 exception_sites: Sequence[str] = (), third_party: Sequence[str] = (),
                 null_fault: bool = True, fault_address: Optional[int] = None,
                 cpu_ms: Optional[Dict[int, float]] = None, check_code: bool = False) -> RefsResult:
    """Decode waits, search the code for each object, and build the wait graph.

    ``waits_owner`` carries what `!locks` proved: waiter -> (section address,
    owner thread index or None).

    It starts from the crash's pointer and from the threads waiting for locks,
    then follows each likely holder: if a holder is itself blocked, what it
    waits for is decoded next, so a chain through SRW locks and events is
    walked to its end.
    """
    user = {m.lower() for m in user_modules}
    modules = [m for m in parse_module_ranges(module_lines) if m.name.lower() in user]
    by_index = {t.index: t for t in threads}
    slots: Dict[str, str] = {}
    named: Dict[str, Optional[str]] = {}

    def action_of(target: str) -> Optional[str]:
        if target in slots:
            return slots[target]
        if not target.startswith("@"):
            return _API.get(api_name(target))
        if target not in named:
            name = None
            for line in run(f"dps {target[1:]} L1"):
                m = _DPS.match(line.strip())
                if m and "?" not in m.group(1):
                    name = m.group(1)
                    break
            if name is None:
                name = import_slots().get(int(target[1:], 16))
            named[target] = _API.get(api_name(name)) if name else None
        return named[target]

    slot_names: Optional[Dict[int, str]] = None

    def import_slots() -> Dict[int, str]:
        # Without a PDB, and without the import table's values in a small
        # dump, the image's own import descriptors still name each slot.
        nonlocal slot_names
        if slot_names is None:
            slot_names = {}
            for module in modules:
                slot_names.update(parse_import_slots(run(f"!dh -i {module.name}"), pointer_size))
        return slot_names

    def in_user(site: str) -> bool:
        return site.split("!", 1)[0].split("+", 1)[0].lower() in user

    targets: Dict[int, Target] = {}
    order: List[int] = []

    def add_target(address: int, label: str, kind: str, why: str, waiters: Sequence[int]) -> None:
        if address not in targets:
            targets[address] = Target(address, label or f"{address:x}", kind, why)
            order.append(address)
        for w in waiters:
            if w not in targets[address].waiters:
                targets[address].waiters.append(w)

    # The crash's pointer, when it came from a global.
    loaded = None
    if fault_site and in_user(fault_site):
        before = parse_instructions(run(f"ub {fault_site} L8"))
        at = parse_instructions(run(f"u {fault_site} L1"))
        loaded = decode_fault_chain(before, at)
        if loaded:
            why = ("the pointer the faulting instruction read through" if loaded[2] == 0 else
                   "it points to the object the faulting instruction read through (its vtable or a field)")
            add_target(loaded[0], loaded[1], "pointer", why,
                       [event_index] if event_index is not None else [])
    if loaded is None and event_index is not None and fault_site and exception_sites:
        # The crash may be inside a function that was handed a bad pointer:
        # look at what your frames below it passed, nearest first.
        def module_of(site: str) -> str:
            return site.split("!", 1)[0].split("+", 1)[0].lower()

        for n, site in enumerate(exception_sites[1:4], 1):
            # Only where your code called into another module: a function of
            # another module was handed the pointer it crashed on.
            inner = exception_sites[n - 1]
            if (not fault_site or not in_user(site) or not in_user(inner)
                    or module_of(site) == module_of(inner)):
                continue
            passed = decode_passed_global(parse_instructions(run(f"ub {site} L8")))
            if passed:
                callee = passed[2] or _strip_offset(inner)
                add_target(passed[0], passed[1], "pointer",
                           f"the pointer {_strip_offset(site) if '!' in site else site} passed to {callee}, "
                           "where the crash is",
                           [event_index])
                break

    heap_facts: List[str] = []
    if heap_error:
        info = parse_heap_error(run("!heap -s"))
        error = info.get("error address")
        if error:
            kind = info.get("error type", "")
            heap_facts.append(f"The heap names the damaged block: {error}"
                              + (f" ({kind})" if kind else "") + ".")
            before = info.get("before")
            if before and "overrun" in kind.lower() or before and not kind:
                lo, hi = _norm(before), _norm(error)
                if 0 < hi - lo <= 0x10000:
                    text = _text_runs(_db_bytes(run(f"db {lo:x} L{min(hi - lo + 0x20, 0x200):x}")))
                    heap_facts.append(
                        f"The block before it starts at {before}; a write past its end is the usual cause."
                        + (" Text found across the damaged header: \"" + " ... ".join(text)[:200] + "\"."
                           if text else ""))
                    # Globals that point into that block, and the code that uses them.
                    for module in modules:
                        for va, size in _data_sections(run(f"!dh -s {module.name}")):
                            count = min(size, MAX_DATA_SCAN) // pointer_size
                            for line in run(f"dp {module.start + va:x} L{count:x}"):
                                parts = line.strip().split()
                                if len(parts) < 2:
                                    continue
                                try:
                                    row = _norm(parts[0])
                                except ValueError:
                                    continue
                                for i, value in enumerate(parts[1:]):
                                    try:
                                        v = _norm(value)
                                    except ValueError:
                                        continue
                                    if lo <= v < hi:
                                        address = row + i * pointer_size
                                        label = "".join(
                                            run(f"ln {address:x}")[:1]).strip() or f"{address:x}"
                                        add_target(address, _ln_name(label) or f"{module.name}+0x{address - module.start:x}", "buffer",
                                                   "holds a pointer into the block before the damaged one", [])
                                        # The heap entry header is two pointers.
                                        targets[address].capacity = hi - lo - 2 * pointer_size

    groups: Dict[Tuple[str, ...], List[ThreadView]] = {}
    for t in threads:
        groups.setdefault(tuple(t.sites), []).append(t)
    group_of = {t.index: tuple(t.sites) for t in threads}
    decoded_groups: Set[Tuple[str, ...]] = set()

    def decode_group(sites: Tuple[str, ...]) -> None:
        if sites in decoded_groups:
            return
        decoded_groups.add(sites)
        members = groups[sites]
        state = members[0].state
        site = next((s for s in sites if in_user(s)), None)
        if site is None:
            return
        wait = decode_wait(parse_instructions(run(f"ub {site} L6")), action_of, _STATE_ACTION.get(state))
        if wait is None:
            return
        action, address, label, how, slot = wait
        if slot:
            slots[slot] = action
        kind = _KIND_BY_ACTION[action]
        if action == "wait" and how != "value":
            return
        why = (f"the {kind} these threads wait for" if kind != "handle"
               else "the handle these threads wait on (kept in this variable)")
        add_target(address, label, kind, why, [t.index for t in members if t.index != event_index])

    # Round one: every group waiting for a lock.
    lock_groups = [g for g, m in groups.items() if m[0].state in ("cs_wait", "srw_wait")]
    for sites in lock_groups[:MAX_WAIT_GROUPS]:
        decode_group(sites)

    code_ranges: Optional[List[Tuple[int, int]]] = None

    def ranges_to_search() -> List[Tuple[int, int]]:
        nonlocal code_ranges
        if code_ranges is None:
            code_ranges = []
            for module in modules:
                if not 0 < module.end - module.start <= MAX_SEARCH_BYTES:
                    continue
                sections = parse_code_sections(run(f"!dh -s {module.name}"))
                if sections:
                    code_ranges.extend((module.start + va, size) for va, size in sections)
                else:
                    code_ranges.append((module.start + 0x1000, module.end - module.start - 0x1000))
        return code_ranges

    reports: Dict[int, TargetReport] = {}

    def search(target: Target) -> TargetReport:
        low = f"{target.address:016x}"[-8:]
        hits: List[Instruction] = []
        for start, size in ranges_to_search():
            found = parse_instructions(run(f"# *{low}* {start:x} L?{size:x}"))
            hits.extend(h for h in found if target.address in [a for _, a in h.memrefs])
        hits = hits[:MAX_HITS]
        detail: Dict[str, List[str]] = {}
        if hits:
            command = "; ".join(
                f".echo {_REF_MARKER} u{n}; u {h.address:x} L6; .echo {_REF_MARKER} f{n}; .fnent {h.address:x}"
                for n, h in enumerate(hits))
            detail = _split(run(command))
        by_function: Dict[str, Toucher] = {}
        ranges: Dict[str, Tuple[int, int]] = {}
        for n, hit in enumerate(hits):
            after = parse_instructions(detail.get(f"u{n}", []))[1:]
            action = _classify_hit(hit, after, target.address, action_of)
            if action == "call" and target.kind == "pointer":
                # With no name for the import (a minidump without the import
                # table), the arguments still tell VirtualFree(p, 0, MEM_RELEASE).
                # The load and the call (or tail jump) usually sit within the
                # few instructions already read.
                upto = next((k for k, i in enumerate(after) if i.mnemonic in ("call", "jmp")), None)
                if upto is not None:
                    args = call_arguments(after[:upto + 1])
                    if args.get(2) == 0 and args.get(3) == _MEM_RELEASE:
                        action = "free"
            if action == "read" and target.kind == "buffer":
                # A buffer handed to a call as a later argument can sit a
                # dozen instructions before the call.
                after = parse_instructions(run(f"u {hit.address:x} L14"))[1:]
                action = _classify_hit(hit, after, target.address, action_of)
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
            if target.kind == "buffer" and action.startswith("call") and action not in toucher.calls:
                call = next((i for i in after if i.mnemonic in ("call", "jmp")), None)
                if call is not None:
                    args = call_arguments(parse_instructions(run(f"ub {call.address:x} L12")) + [call])
                    callee = action[5:] if action.startswith("call ") else ""
                    if call.memrefs:
                        for line in run(f"dps {call.memrefs[0][1]:x} L1"):
                            m = _DPS.match(line.strip())
                            if m and "!" in m.group(1):
                                callee = _strip_offset(m.group(1))
                    if action == "call" and callee:
                        # No symbols for the caller: name the call by its
                        # import slot, so it reads as a hand-off like any other.
                        toucher.actions[toucher.actions.index(action)] = action = f"call {callee}"
                    toucher.calls[action] = (callee, args)
            if hit.source and action not in toucher.sources:
                toucher.sources[action] = hit.source
            if module and begin is not None and end is not None:
                ranges[name] = (begin, end)
                toucher.start = module.start + begin
        for name, toucher in by_function.items():
            for t in threads:
                for site in t.sites:
                    if "!" in site:
                        if _strip_offset(site).lower() == name.lower():
                            toucher.threads.append(t.index)
                            break
                        continue
                    off = _frame_offset(site)
                    if off and name in ranges and off[0] == name.split("+", 1)[0].lower():
                        begin, end = ranges[name]
                        if begin <= off[1] < end:
                            toucher.threads.append(t.index)
                            break
        # Who calls a function that nulls the pointer: the writer may have
        # returned (or been inlined) by the time the dump was written, but its
        # caller is usually still on a stack.
        for toucher in by_function.values():
            wanted = ("write 0" in toucher.actions or "free" in toucher.actions if target.kind == "pointer" else
                      target.kind == "buffer" and not toucher.threads
                      and any(a != "write" for a in toucher.actions))
            if wanted and toucher.start is not None:
                toucher.callers = callers_of(toucher.start, toucher.caller_sources)
        report = TargetReport(target, list(by_function.values()), bool(ranges_to_search()))
        _explain(report, event_index, null_fault)
        return report

    def function_of(address: int, header: Optional[str]) -> Tuple[str, Optional[Tuple[int, int]]]:
        module = next((m for m in modules if m.start <= address < m.end), None)
        begin = end = None
        for line in run(f".fnent {address:x}"):
            b = _FNENT_BEGIN.search(line)
            e = _FNENT_END.search(line)
            if b:
                begin = _norm(b.group(1))
            if e:
                end = _norm(e.group(1))
        if header and "!" in header:
            name = header
        elif module and begin is not None:
            name = f"{module.name}+0x{begin:x}"
        else:
            name = header or f"{address:x}"
        rng = (module.start + begin, module.start + end) if module and begin is not None and end is not None else None
        return name, rng

    def threads_in(name: str, rng: Optional[Tuple[int, int]]) -> List[int]:
        inside = []
        for t in threads:
            for site in t.sites:
                if "!" in site:
                    if _strip_offset(site).lower() == name.lower():
                        inside.append(t.index)
                        break
                    continue
                off = _frame_offset(site)
                module = next((m for m in modules if off and m.name.lower() == off[0]), None)
                if off and rng and module and rng[0] <= module.start + off[1] < rng[1]:
                    inside.append(t.index)
                    break
        return inside

    def callers_of(start: int, sources: Dict[str, str]) -> List[Tuple[str, List[int]]]:
        low = f"{start:016x}"[-8:]
        found: List[Instruction] = []
        for begin, size in ranges_to_search():
            found.extend(h for h in parse_instructions(run(f"# *{low}* {begin:x} L?{size:x}"))
                         if h.mnemonic in ("call", "jmp")
                         and f"{start:016x}" in h.operands.replace("`", "").lower())
        out: List[Tuple[str, List[int]]] = []
        seen = set()
        for hit in found[:6]:
            name, rng = function_of(hit.address, hit.function)
            if name in seen:
                continue
            seen.add(name)
            if hit.source:
                sources[name] = hit.source
            out.append((name, threads_in(name, rng)))
        return out

    # Threads that burn CPU in a loop of your code.
    spins = find_spins(run, threads, cpu_ms or {}, in_user)
    for spin in spins:
        if spin.flag is not None:
            add_target(spin.flag[0], spin.flag[1], "flag",
                       f"the value thread{_plural(spin.threads)[0]} {', '.join(map(str, spin.threads))} "
                       f"spin{'' if len(spin.threads) > 1 else 's'} on, waiting for it to change", spin.threads)

    # Search, then follow holders that are blocked themselves.
    for _ in range(4):
        fresh = [a for a in order if a not in reports][:max(0, MAX_TARGETS - len(reports))]
        if not fresh:
            break
        for address in fresh:
            reports[address] = search(targets[address])
        follow = set()
        for address in fresh:
            report = reports[address]
            follow.update(report.holders)
        for waiter, (_, owner) in waits_owner.items():
            if owner is not None:
                follow.add(owner)
        for index in sorted(follow):
            view = by_index.get(index)
            if view and view.state in ("cs_wait", "srw_wait", "wait") and index != event_index:
                decode_group(group_of[index])

    result = RefsResult(reports=[reports[a] for a in order if a in reports], heap_facts=heap_facts)
    result.pools = find_pool_stalls(run, threads, in_user)
    result.import_hooks = find_import_hooks(run, exception_sites, in_user, third_party,
                                            parse_module_ranges(module_lines))
    for report in result.reports:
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
    for waiter, (address, owner) in waits_owner.items():
        if owner is None or any(owner in hs for _, _, hs in result.edges.get(waiter, [])):
            continue
        result.edges.setdefault(waiter, []).append((address, "critical section", [owner]))
    for spin in spins:
        if spin.flag or spin.narrow_counter:
            result.notes.append(_explain_spin(spin, reports.get(spin.flag[0]) if spin.flag else None))
    if check_code:
        result.notes[:0] = check_code_images(run, exception_sites, in_user, modules)
    if loaded and fault_address and 0x10000 <= fault_address <= 0xFFFFFFFF and pointer_size == 8:
        note = value_writer_note(run, fault_address, loaded, reports.get(loaded[0]), event_index,
                                 ranges_to_search(), function_of)
        if note:
            result.notes.insert(0, note)
    # A thread waiting for thread pool callbacks waits for the workers running them.
    running_callbacks = [t.index for t in threads
                         if any("TppWorkpExecuteCallback" in s for s in t.sites)]
    for t in threads:
        if any(_strip_offset(s).lower().endswith(("!tpwaitforwork", "!waitforthreadpoolworkcallbacks"))
               for s in t.sites):
            others = [i for i in running_callbacks if i != t.index]
            if others:
                result.edges.setdefault(t.index, []).append(
                    ("WaitForThreadpoolWorkCallbacks", "work callback", others))
    result.cycles = find_cycles({w: [h for _, _, hs in e for h in hs] for w, e in result.edges.items()})
    return result


@dataclass
class Spin:
    threads: List[int]
    function: str
    cpu_ms: float
    source: Optional[str] = None
    #: (address, label) of a global the loop only reads and exits on.
    flag: Optional[Tuple[int, str]] = None
    #: (increment, compare) when the loop counts with an 8- or 16-bit register.
    narrow_counter: Optional[Tuple[str, str, int]] = None


_NARROW = {**{r: 8 for r in ("al", "bl", "cl", "dl", "sil", "dil", "bpl", "spl", "ah", "bh", "ch", "dh")},
           **{f"r{n}b": 8 for n in range(8, 16)},
           **{r: 16 for r in ("ax", "bx", "cx", "dx", "si", "di", "bp")},
           **{f"r{n}w": 16 for n in range(8, 16)}}
_BRANCH = re.compile(rf"\(({_ADDR})\)\s*$", re.IGNORECASE)
MIN_SPIN_MS = 1000


def find_spins(run, threads: Sequence[ThreadView], cpu_ms: Dict[int, float], in_user) -> List[Spin]:
    """Groups of threads running a loop of your code with a lot of CPU: what the loop waits on."""
    groups: Dict[str, List[int]] = {}
    for t in threads:
        if not t.state.startswith("running") or cpu_ms.get(t.index, 0) < MIN_SPIN_MS or not t.sites:
            continue
        site = t.sites[0]
        if in_user(site):
            groups.setdefault(site, []).append(t.index)
    out: List[Spin] = []
    for site, members in list(groups.items())[:3]:
        instrs = parse_instructions(run(f"uf {site}"))[:400]
        loops = []
        for n, ins in enumerate(instrs):
            if not ins.mnemonic.startswith("j"):
                continue
            m = _BRANCH.search(ins.operands)
            if not m:
                continue
            dest = _norm(m.group(1))
            if dest <= ins.address:
                body = [i for i in instrs if dest <= i.address <= ins.address]
                if body and not any(i.mnemonic == "call" for i in body):
                    loops.append(body)
        if not loops:
            continue
        body = min(loops, key=len)
        name = _strip_offset(site) if "!" in site else (instrs[0].function if instrs and instrs[0].function else site)
        spin = Spin(sorted(members), name,
                    max(cpu_ms.get(i, 0) for i in members), body[0].source)
        written = {a for i in body for a in [_norm(x.group(2)) for x in _MEMREF.finditer(i.operands.partition(",")[0])]
                   if i.mnemonic in _WRITES}
        for i in body:
            for label, address in i.memrefs:
                if address not in written and re.fullmatch(r"[\w.]+(?:!\w+|\+0x[0-9a-f]+)", label or "", re.I):
                    spin.flag = (address, label)
                    break
            if spin.flag:
                break
        for n, i in enumerate(body):
            reg = i.operands.split(",")[0].strip().lower()
            if i.mnemonic in ("inc", "add") and reg in _NARROW:
                compare = next((c for c in body[n:] + body[:n] if c.mnemonic == "cmp"), None)
                if compare is not None:
                    spin.narrow_counter = (f"{i.mnemonic} {i.operands}", f"cmp {compare.operands}", _NARROW[reg])
                    spin.flag = None
                    break
        out.append(spin)
    return out


def _explain_spin(spin: Spin, report: Optional["TargetReport"]) -> str:
    who = f"thread{_plural(spin.threads)[0]} {', '.join(map(str, spin.threads))}"
    cpu = f"{spin.cpu_ms / 1000:.1f} s of CPU" + (" each" if len(spin.threads) > 1 else "")
    if spin.narrow_counter:
        inc, cmp, bits = spin.narrow_counter
        return (f"A loop that cannot end: {who} {_plural(spin.threads)[1]} running {spin.function}{_at(spin.source)} "
                f"({cpu}). Its loop counter is {'an' if bits == 8 else 'a'} {bits}-bit register (`{inc}`), which wraps from "
                f"{2 ** bits - 1} to 0, and the loop compares it with a wider bound (`{cmp}`): when the bound "
                f"is {2 ** bits} or more, the condition never fails. Make the counter as wide as the bound.")
    if spin.flag is None:
        return (f"Busy CPU in your code: {who} {_plural(spin.threads)[1]} looping in {spin.function}"
                f"{_at(spin.source)} ({cpu}), with no call inside the loop. Check what should end it.")
    label = spin.flag[1]
    text = (f"A busy wait that never ends: {who} spin in {spin.function}{_at(spin.source)} ({cpu}), "
            f"waiting for `{label}` to change.")
    writers = [t for t in (report.touchers if report else []) if any(a.startswith("write") for a in t.actions)
               and t.function != spin.function]
    if not writers:
        return text + (" No code in your modules writes it, so nothing will. Find what was meant to set it, "
                       "and wait on an event rather than spinning.")
    idle = [t for t in writers if not t.threads]
    names = ", ".join(f"{t.function}{_at(next((v for k, v in t.sources.items() if k.startswith('write')), None))}"
                      for t in writers)
    if idle and len(idle) == len(writers):
        return text + (f" Only {names} {'sets' if len(writers) == 1 else 'set'} it, and no thread is in "
                       f"{'it' if len(writers) == 1 else 'them'} now: it ran and returned without setting it "
                       "(look for an early return or error path), or it never ran. Fix that path so it sets "
                       "the flag or reports the failure, and wait on an event rather than spinning.")
    busy = [t for t in writers if t.threads]
    return text + " " + "; ".join(f"{t.function} sets it and {_threads(t.threads)} "
                                  f"{_plural(t.threads)[1]} in it now" for t in busy) + \
        ": it may be slow or blocked before it gets there."


_CHKIMG_AT = re.compile(rf"^\s*({_ADDR})\s+-\s+(\S+)", re.IGNORECASE)
_CHKIMG_BYTES = re.compile(r"\[\s*([0-9a-f ]+?)\s*:\s*([0-9a-f ]+?)\s*\]", re.IGNORECASE)


def check_code_images(run, exception_sites: Sequence[str], in_user, modules: Sequence["Module"]) -> List[str]:
    """Compare the code of your modules on the crashing stack with their files."""
    names = []
    for site in exception_sites[:4]:
        name = site.split("!", 1)[0].split("+", 1)[0]
        if in_user(site) and name not in names:
            names.append(name)
    if not names:
        names = [m.name for m in modules][:2]
    notes = []
    for name in names[:2]:
        lines = run(f"!chkimg -d {name}")
        diffs = []
        for n, line in enumerate(lines):
            m = _CHKIMG_AT.match(line)
            if m:
                pair = next((_CHKIMG_BYTES.search(x) for x in lines[n + 1:n + 3] if _CHKIMG_BYTES.search(x)), None)
                diffs.append((m.group(2), pair.group(1).split() if pair else [], pair.group(2).split() if pair else []))
        if not diffs:
            continue
        where, old, new = diffs[0]
        bits = sum(bin(int(a, 16) ^ int(b, 16)).count("1") for a, b in zip(old, new))
        change = (f" ({' '.join(old)} in the file, {' '.join(new)} in memory" +
                  (": a single bit)" if bits == 1 else ")") if old else "")
        more = f", and {len(diffs) - 1} more place{'s' if len(diffs) > 2 else ''}" if len(diffs) > 1 else ""
        cause = ("A single flipped bit in loaded code points to failing memory (RAM) on that machine"
                 if bits == 1 and len(diffs) == 1 else
                 "Changed code points to something patching it (a hook, a tool) or to failing memory")
        notes.append(f"The code in memory is not the code in the file: {name} differs from its image at {where}"
                     f"{change}{more}. The crash follows from that changed code, not from your source. {cause}; "
                     "check the machine (memory diagnostics) and whether other dumps from it crash in odd places.")
    return notes


def value_writer_note(run, value: int, loaded: Tuple[int, str, int], report: Optional["TargetReport"],
                      event_index, code_ranges, function_of) -> Optional[str]:
    """A crash on a small non-pointer value read from a global: who writes that value as data."""
    text = value.to_bytes(4, "little").rstrip(b"\0")
    shown = f' ("{text.decode()}" as text)' if text and all(32 <= c < 127 for c in text) else ""
    pattern = f"{value:X}h"
    hits: List[Instruction] = []
    for start, size in code_ranges:
        hits.extend(h for h in parse_instructions(run(f"# *{pattern}* {start:x} L?{size:x}"))
                    if h.mnemonic == "mov" and re.search(rf"\b0?{pattern}$", h.operands.replace(" ", ""), re.I))
    if not hits:
        return None
    hit = hits[0]
    name, _ = function_of(hit.address, hit.function)
    before = parse_instructions(run(f"ub {hit.address:x} L6"))
    call = next((i for i in reversed(before) if i.mnemonic == "call"), None)
    callee = None
    if call is not None:
        m = re.match(r"(\S+?)\s*\(", call.operands)
        callee = m.group(1) if m and "[" not in call.operands else None
        if callee and "!" in callee:
            callee = _strip_offset(callee)
    label = loaded[1]
    writers = {t.function.lower() for t in (report.touchers if report else [])
               if any(a.startswith("write") for a in t.actions)}
    who = f"thread {event_index}" if event_index is not None else "the crashing thread"
    out = (f"A value your code writes as data was followed as a pointer: {who} crashed on {value:#x}{shown}, "
           f"which it took from `{label}`. {name} stores exactly that value{_at(hit.source)}")
    if callee and callee.lower() in writers:
        out += (f", right after calling {callee}, which writes `{label}`. That is a write to an object after it "
                "was handed back: while an object is free, the pool keeps its free-list link in it, and the next "
                f"allocation followed the value you wrote. Fix {name}: finish with the object before releasing it.")
    else:
        out += (". Check whether that store can reach memory it no longer owns (an object already released "
                "or reused).")
    return out


def find_import_hooks(run, exception_sites: Sequence[str], in_user, third_party: Sequence[str],
                      modules: Sequence[Module]) -> List[Tuple[str, str, str]]:
    """Calls of your frames on the crashing stack that went into another product.

    A frame of your own that called into another product's module did so
    through an import slot: when that slot points into the other module
    rather than the DLL it names, the other product redirected it (a hook).
    """
    others = {name.lower() for name in third_party}
    if not others:
        return []
    hooks = []
    for n in range(1, len(exception_sites)):
        callee, site = exception_sites[n - 1], exception_sites[n]
        if not in_user(site) or callee.split("!", 1)[0].split("+", 1)[0].lower() not in others:
            continue
        call = parse_instructions(run(f"ub {site} L1"))
        if not call or call[-1].mnemonic != "call" or not call[-1].memrefs:
            continue
        symbol, slot = call[-1].memrefs[0]
        for line in run(f"dps {slot:x} L1"):
            m = _DPS.match(line.strip())
            if m:
                imported = symbol.split("!", 1)[-1].replace("__imp_", "").replace("_imp_", "")
                hooks.append((_strip_offset(site), imported, m.group(1)))
                break
    return hooks


_WAITING = ("cv_wait", "wait", "srw_wait", "cs_wait")
#: Frames of your own between the call that starts a task and the wait, at the
#: least, before the wait counts as inside a task rather than in the loop.
MIN_TASK_DEPTH = 3


def _indirect_call(instrs: Sequence[Instruction]) -> Optional[Instruction]:
    """The call just before a return address, when it goes through a register or memory.

    A pool runs each queued task through a function pointer (`std::function`, a
    virtual call); a call the debugger can resolve to an address is direct, and
    a call through an import slot names the slot's address.
    """
    last = instrs[-1] if instrs else None
    if last is None or last.mnemonic != "call" or "(" in last.operands:
        return None
    return last


def find_pool_stalls(run, threads: Sequence[ThreadView], in_user) -> List[PoolStall]:
    """Pools without symbols whose every worker waits inside a task.

    With symbols, the triage tells a worker loop from a task by name. Without
    them, the code still shows it: the loop calls each task through a function
    pointer, so a worker that waits several frames below such a call is busy
    in a task, not waiting for new work. When every thread that shares that
    loop is busy like this, none is free to run more work.
    """
    by_sites: Dict[Tuple[str, ...], List[ThreadView]] = {}
    for t in threads:
        by_sites.setdefault(tuple(t.sites), []).append(t)
    stalls: List[PoolStall] = []
    for sites, members in by_sites.items():
        own = [i for i, site in enumerate(sites) if in_user(site)]
        if (len(members) < 2 or members[0].state not in _WAITING or len(own) <= MIN_TASK_DEPTH
                or any("!" in sites[i] for i in own)):
            continue
        command = "; ".join(f".echo {_REF_MARKER} p{i}; ub {sites[i]} L1" for i in own)
        found = _split(run(command))
        dispatch = None
        for i in reversed(own):
            call = _indirect_call(parse_instructions(found.get(f"p{i}", [])))
            inner = [j for j in own if j < i]
            outer = [j for j in own if j > i]
            if call and len(inner) >= MIN_TASK_DEPTH and outer:
                dispatch = (i, call)
                break
        if dispatch is None:
            continue
        i, call = dispatch
        tail = sites[i:]
        pool = [t for t in threads if tuple(t.sites[-len(tail):]) == tail and len(t.sites) > len(tail)]
        if any(t.state not in _WAITING for t in pool) or len(pool) < 2:
            continue
        wait_site = sites[own[0]]
        pool_ids = {t.index for t in pool}
        also = [t.index for t in threads if t.index not in pool_ids
                and next((s for s in t.sites if in_user(s)), None) == wait_site]
        stalls.append(PoolStall(sorted(pool_ids), sites[i], f"{call.mnemonic} {call.operands}",
                                wait_site, also))
    return stalls


def _ln_name(line: str) -> Optional[str]:
    m = re.match(r"^\(([0-9a-f`]+)\)\s+(\S+)", line.strip(), re.IGNORECASE)
    if not m:
        return None
    name = m.group(2)
    return name[:-2] if name.endswith("+0") else name.rstrip("|")


def _plural(indexes: Sequence[int]) -> Tuple[str, str]:
    return ("s" if len(indexes) > 1 else ""), ("are" if len(indexes) > 1 else "is")


def _at(source: Optional[str]) -> str:
    return f" ({source})" if source else ""


def _threads(indexes: Sequence[int]) -> str:
    s, _ = _plural(indexes)
    return f"thread{s} {', '.join(map(str, indexes))}"


def _explain(report: TargetReport, event_index, null_fault: bool = True) -> None:
    target = report.target
    waiters = set(target.waiters)
    facts = report.facts
    if target.kind == "pointer":
        reader = next((t for t in report.touchers if event_index in t.threads), None)
        crashed = ((f"thread {event_index} crashed using the null it read from `{target.label}`" if null_fault
                    else f"thread {event_index} crashed using the pointer in `{target.label}`")
                   + (f" in {reader.function}{_at(next(iter(reader.sources.values()), None))}" if reader else "")
                   + ("; the null came from this variable, not from a parameter or a local" if null_fault else ""))
        freers = [t for t in report.touchers if "free" in t.actions]
        if freers and event_index in waiters:
            w = freers[0]
            via = [(name, [i for i in idx if i != event_index]) for name, idx in w.callers]
            inside = [i for i in w.threads if i != event_index]
            where = (f"{_threads(inside)} {_plural(inside)[1]} in it now" if inside else
                     "it is called from " + ", ".join(
                         f"{name}{_at(w.caller_sources.get(name))}"
                         + (f" ({_threads(idx)} in it now)" if idx else " (no thread is in it now: "
                            "the thread that ran it has finished)") for name, idx in via)
                     if via else "no thread is in it now")
            report.summary = (
                f"Use after free: thread {event_index} crashed using memory reached through "
                f"`{target.label}`" + (f" in {reader.function}{_at(next(iter(reader.sources.values()), None))}"
                                       if reader else "")
                + f". {w.function} frees what it points to{_at(w.sources.get('free'))} and leaves the "
                f"pointer as it was; {where}. The crash happened later, in code that still trusted the "
                "pointer, so the bug is in the code that frees it: clear or replace the pointer when "
                "freeing, and make sure nothing still uses the object then.")
            facts.append(f"{w.function} frees what it points to and does not clear the pointer.")
            report.holders.extend(inside)
        writers = [t for t in report.touchers if any(a.startswith("write") for a in t.actions)]
        writers.sort(key=lambda t: "write 0" not in t.actions)
        for w in writers:
            if "write 0" not in w.actions:
                facts.append(f"{w.function} also stores to it.")
                continue
            inside = [i for i in w.threads if i != event_index]
            via = [(name, [i for i in idx if i != event_index]) for name, idx in w.callers]
            via = [(name, idx) for name, idx in via if idx]
            text = f"{w.function} stores 0 (null) to it"
            if inside:
                s, are = _plural(inside)
                text += f"; thread{s} {', '.join(map(str, inside))} {are} inside it now"
            elif via:
                parts = []
                for name, idx in via:
                    s, are = _plural(idx)
                    parts.append(f"{name} (thread{s} {', '.join(map(str, idx))} {are} in it now)")
                text += "; it is called from " + ", ".join(parts)
            others = sorted({i for i in inside} | {i for _, idx in via for i in idx})
            if report.summary is None and null_fault and event_index is not None and event_index in waiters:
                where = f"the store of 0 is in {w.function}{_at(w.sources.get('write 0'))}"
                if inside:
                    where += f" and {_threads(inside)} {_plural(inside)[1]} running it now"
                elif via:
                    name, idx = via[0]
                    where += (f" and {_threads(idx)} {_plural(idx)[1]} in {name}, which calls it"
                              f"{_at(w.caller_sources.get(name))}")
                report.summary = (
                    (f"A race on `{target.label}`: " if others else f"A null `{target.label}`: ")
                    + crashed + ". In the code, " + where + "."
                    + (" Nothing orders the store against the read, so the fix is where it is nulled: "
                       "build the new value first and publish it in one step (or under a lock), then "
                       "add a null check at the read." if others else
                       " Check whether that store can run before or while this read."))
            if others:
                text += (". Another thread can null the pointer while this one reads it, with no "
                         "lock between them: a race. The fix belongs where it is nulled, not only in "
                         "a null check at the crash")
                report.holders.extend(others)
            facts.append(text + ".")
        if report.touchers and not writers:
            facts.append("No instruction in your modules stores to it directly; it may be set "
                         "through a pointer or by another module.")
        if (report.summary is None and not null_fault and event_index is not None and event_index in waiters
                and "passed to" in target.why):
            others = [t for t in report.touchers if event_index not in t.threads
                      and any(a.startswith("call") or a == "free" for a in t.actions)]
            callee = target.why.split("passed to ", 1)[1].split(",")[0]
            report.summary = (
                f"A bad pointer handed to another module: thread {event_index} crashed in {callee} reading "
                f"memory that is not there (released, or never mapped). The pointer came from "
                f"`{target.label}`, which " + (reader.function if reader else "your code")
                + (_at(next(iter(reader.sources.values()), None)) if reader else "") + " passed to it. "
                + ("Other code that hands the same pointer to a call: " + ", ".join(
                    t.function + (f" ({_threads(t.threads)} in it now)" if t.threads else " (no thread is in it now)")
                    for t in others) + "; check whether it releases the memory without clearing the pointer. "
                   if others else "")
                + "The module that crashed only received the pointer; the bug is most likely in the code "
                "that owns and releases that memory.")
        if report.summary is None and null_fault and event_index is not None and event_index in waiters:
            report.summary = (f"A null `{target.label}`: {crashed}. "
                              + ("Code that sets it: " + ", ".join(
                                  f"{t.function}{_at(next(iter(t.sources.values()), None))}" for t in writers)
                                 + "; check whether it can run after this read." if writers else
                                 "No code in your modules stores to it, so it was most likely never set."))
        return
    if target.kind in ("critical section", "SRW lock"):
        acquire = "enter" if target.kind == "critical section" else "acquire"
        release = "leave" if target.kind == "critical section" else "release"
        leaky = [t for t in report.touchers if acquire in t.actions
                 and release not in t.actions and "call" not in t.actions]
        for t in leaky:
            facts.append(f"{t.function} takes it and never releases it in the same function: "
                         "it returns holding the lock, unless another function releases it.")
        # Through an import the dump cannot name, a call with the lock's
        # address may be the acquire.
        likely = sorted({i for t in report.touchers if acquire in t.actions
                         for i in t.threads if i not in waiters})
        possible = sorted({i for t in report.touchers
                           if "call" in t.actions and acquire not in t.actions
                           for i in t.threads if i not in waiters})
        candidates = likely or ([] if leaky else possible)
        report.holders.extend(candidates)
        if likely:
            s, are = _plural(likely)
            facts.append(f"Thread{s} {', '.join(map(str, likely))} {are} inside a function "
                         "that takes it and not waiting for it: the likely holder.")
        elif candidates:
            s, are = _plural(candidates)
            facts.append(f"Thread{s} {', '.join(map(str, candidates))} {are} inside a function that "
                         "passes it to a call this dump cannot name (no symbols): a possible holder.")
        elif report.touchers:
            facts.append("No live thread is inside a function that takes it, other than its waiters"
                         + (f": the holder most likely ran {', '.join(t.function for t in leaky)} and "
                            "exited or returned without releasing it (an orphaned lock)." if leaky
                            else "."))
            if leaky and waiters:
                w = sorted(waiters)
                report.summary = (
                    f"An orphaned lock: {_threads(w)} wait for {target.kind} `{target.label}`, but no live "
                    "thread runs code that takes it. "
                    + "; ".join(f"{t.function} takes it{_at(t.sources.get(acquire))} and never releases it"
                                for t in leaky)
                    + ", so whoever ran that returned holding it. Look for a return or exception path "
                    "that skips the release (use a scoped lock guard).")
        return
    if target.kind == "buffer":
        # A function that only stores the pointer (the allocation) is not the
        # writer; one that hands the block to a copy routine likely is.
        users = [t for t in report.touchers if any(a != "write" for a in t.actions)]
        users.sort(key=lambda t: not any(a.startswith("call ") for a in t.actions))
        for t in users:
            copies = [a[5:] for a in t.actions if a.startswith("call ")]
            inside = [i for i in t.threads if i != event_index]
            via = [(name, [i for i in idx if i != event_index]) for name, idx in t.callers]
            via = [(name, idx) for name, idx in via if idx]
            text = f"{t.function} " + (f"passes it to {', '.join(copies)}" if copies else "reads it")
            if inside:
                s, are = _plural(inside)
                text += f"; thread{s} {', '.join(map(str, inside))} {are} inside it now"
            elif via:
                text += "; it is called from " + ", ".join(
                    f"{name} (thread{_plural(idx)[0]} {', '.join(map(str, idx))} {_plural(idx)[1]} in it now)"
                    for name, idx in via)
            if copies:
                text += ": the likely write past the end of that block"
                if report.summary is None:
                    action = next(a for a in t.actions if a.startswith("call "))
                    runner = (f"{_threads(inside)} {_plural(inside)[1]} in it now" if inside else
                              f"it is called from {via[0][0]}{_at(t.caller_sources.get(via[0][0]))}, where "
                              f"{_threads(via[0][1])} {_plural(via[0][1])[1]} now" if via else
                              "no thread is in it now")
                    callee, args = t.calls.get(action, (copies[0], {}))
                    size = f" (a {target.capacity}-byte block)" if target.capacity else ""
                    told = [n for n, v in sorted(args.items()) if target.capacity and v == target.capacity]
                    other_module = "!" in callee and callee.split("!", 1)[0].lower() != \
                        t.function.split("!", 1)[0].split("+", 1)[0].lower()
                    if told and other_module:
                        report.summary = (
                            f"A heap overrun in another module: {t.function} passes `{target.label}`{size}, "
                            f"the heap block just before the damaged one, to {callee}"
                            f"{_at(t.sources.get(action))}, and passes {target.capacity} (0x{target.capacity:x}) "
                            f"as argument {told[0]}, the block's exact size; {runner}. If that argument is "
                            f"the buffer's capacity, as it looks, {callee.split('!', 1)[0]} wrote past the "
                            "capacity it was told: the bug is in that module, not in your call. Check the "
                            "function's documented contract, and compare the text across the damaged header "
                            "(above) with what that module writes.")
                    else:
                        report.summary = (
                            f"A heap overrun: {t.function} passes `{target.label}`{size}, the heap block just "
                            f"before the damaged one, to {callee}{_at(t.sources.get(action))}"
                            + (f" (constant arguments: " + ", ".join(f"#{n} = {v} (0x{v:x})" for n, v in sorted(args.items())) + ")"
                               if args else "")
                            + f"; {runner}. That copy writing past the end of the block is the likely "
                            "corruption; the thread that crashed only found it later. Check the length it "
                            "copies against the size the block was allocated with.")
            facts.append(text + ".")
            report.holders.extend(inside + [i for _, idx in via for i in idx])
        if not users:
            facts.append("Only stored by " + ", ".join(t.function for t in report.touchers)
                         + "; no code in your modules reads it directly.")
        return
    if target.kind == "handle":
        signalers = [t for t in report.touchers if "signal" in t.actions or "call" in t.actions]
        for t in signalers:
            inside = [i for i in t.threads if i not in waiters]
            report.holders.extend(inside)
            s, are = _plural(inside)
            verb = "signals it" if "signal" in t.actions else "passes it to a call"
            facts.append(f"{t.function} {verb}"
                         + (f"; thread{s} {', '.join(map(str, inside))} {are} inside it and would "
                            "do so if it got that far." if inside else
                            "; no thread is inside that function now."))
        if report.touchers and not signalers:
            facts.append("No function in your modules signals it through this variable.")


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
