"""Kernel crash triage: what a blue screen (or a hang dump) says about your driver.

`!analyze -v` names the module on top of the faulting stack. In a kernel dump that
is often the wrong place to look: the pool notices an overrun when someone frees the
next block, a vendor driver faults on a pointer your driver handed it, a lock order
inversion shows up as a hang that someone dumped with an NMI. This module runs the
few commands that tell those apart and says which code to read, with file:line.

Everything here is read from kd output, never from the guest: the same commands work
on a kernel memory dump and, with less to go on, on a minidump.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from . import code_refs
from .code_refs import Instruction, parse_instructions, call_arguments

_PROMPT = re.compile(r"^\s*(?:\d+:\s*)?kd>\s?", re.IGNORECASE)
_ADDR = r"(?:[0-9a-f]{8}`[0-9a-f]{8}|[0-9a-f]{8,16})"
_FRAME = re.compile(rf"^([0-9a-f]{{2,}})\s+{_ADDR}\s+({_ADDR})\s+(.+?)\s*$", re.IGNORECASE)
_SOURCE = re.compile(r"^(.*?)\s+\[(.+?) @ (\d+)\]\s*$")
_LM = re.compile(rf"^({_ADDR})\s+({_ADDR})\s+(\S+)\s+(?:[#M]\s+)?\(([^)]*)\)\s*(.*)$", re.IGNORECASE)
_RAW_CALL = re.compile(rf"^({_ADDR})$", re.IGNORECASE)

# Bugchecks raised when the machine was stopped from outside (a hang dump).
_HANG_CODES = {0x80, 0xE2, 0x1C8, 0x9E}
# Bugchecks that report a pool corruption the pool itself noticed.
_POOL_CODES = {0x19, 0xC2, 0x13A, 0xC5}
_POOL_FREE = ("exfreepool", "exfreepoolwithtag", "exfreepool2", "exfreeheappool", "expfreepool",
              "exfreepoolwithtagandcallers", "rtlphpfreeheap", "rtlphpvsfree", "rtlphplfhfree")
_RAISE = {"keacquirespinlockraisetodpc": "spin lock", "keacquirespinlock": "spin lock",
          "kfacquirespinlock": "spin lock", "keacquirespinlockatdpclevel": "spin lock",
          "keacquireinstackqueuedspinlock": "queued spin lock",
          "keacquireinstackqueuedspinlockatdpclevel": "queued spin lock",
          "keacquirespinlockforcontrolevent": "spin lock",
          "exacquirespinlockexclusive": "spin lock", "exacquirespinlockshared": "spin lock",
          "kfraiseirql": "raised IRQL", "keraiseirql": "raised IRQL", "keraiseirqltodpclevel": "raised IRQL",
          "keacquireinterruptspinlock": "interrupt spin lock"}
_LOWER = ("kereleasespinlock", "kfreleasespinlock", "kereleasespinlockfromdpclevel",
          "kereleaseinstackqueuedspinlock", "kereleaseinstackqueuedspinlockfromdpclevel",
          "exreleasespinlockexclusive", "exreleasespinlockshared", "kflowerirql", "kelowerirql",
          "kereleaseinterruptspinlock")
_RELEASE = {"mmunmaplockedpages": "unmaps", "mmfreepagesfrommdl": "frees the pages of",
            "exfreepool": "frees", "exfreepoolwithtag": "frees", "exfreepool2": "frees",
            "iofreemdl": "frees", "mmunmapiospace": "unmaps", "mmfreecontiguousmemory": "frees",
            "mmfreecontiguousmemoryspecifycache": "frees", "mmunmapviewinsystemspace": "unmaps",
            "zwunmapviewofsection": "unmaps", "mmunmapreservedmapping": "unmaps",
            "obfdereferenceobject": "dereferences", "obdereferenceobject": "dereferences",
            "mmfreenoncachedmemory": "frees", "exfreetolookasidelistex": "frees",
            "exfreetonpagedlookasidelist": "frees"}
_PAGED_POOL_TYPES = {1, 5, 33, 37}            # PagedPool, ...CacheAligned, ...Session
_POOL_FLAG_PAGED = 0x100
_ALLOC = ("exallocatepoolwithtag", "exallocatepool", "exallocatepool2", "exallocatepool3",
          "exallocatepoolwithquotatag", "exallocatepoolwithtagpriority")
_ARG_REGS = ("rcx", "rdx", "r8", "r9")
_NONVOLATILE = ("rbx", "rbp", "rdi", "rsi", "r12", "r13", "r14", "r15")


def _clean(lines: Iterable[str]) -> List[str]:
    out = []
    for line in lines:
        line = _PROMPT.sub("", line.rstrip())
        if line.strip():
            out.append(line)
    return out


def _hex(text: str) -> int:
    return int(text.replace("`", ""), 16)


def _fmt(value: int) -> str:
    text = f"{value:016x}"
    return f"{text[:8]}`{text[8:]}"


def _api(symbol: str) -> str:
    """`fabnet!_imp_ExFreePoolWithTag` -> `exfreepoolwithtag`."""
    name = symbol.split("!", 1)[-1]
    for prefix in ("__imp_", "_imp_"):
        if name.startswith(prefix):
            name = name[len(prefix):]
    return re.sub(r"\+0x[0-9a-f]+$", "", name, flags=re.IGNORECASE).lower()


def _function(site: str) -> str:
    return re.sub(r"\+0x[0-9a-f]+$", "", site, flags=re.IGNORECASE)


@dataclass
class Frame:
    number: int
    ret: int
    site: str
    source: Optional[str] = None      # "file:line"

    @property
    def module(self) -> str:
        return self.site.split("!", 1)[0].split("+", 1)[0].lower() if "!" in self.site or "+" in self.site else ""

    @property
    def function(self) -> str:
        return _function(self.site)

    @property
    def raw(self) -> Optional[int]:
        """The address, for a frame the debugger could not put in any module."""
        m = re.fullmatch(rf"0x({_ADDR})", self.site, re.IGNORECASE)
        return _hex(m.group(1)) if m else None

    def where(self) -> str:
        return f"`{self.site}`" + (f" ({_short(self.source)})" if self.source else "")


@dataclass
class Module:
    name: str
    start: int
    end: int
    symbols: str
    path: str

    @property
    def yours(self) -> bool:
        return "private" in self.symbols.lower()

    @property
    def microsoft(self) -> bool:
        s = self.symbols.lower()
        return self.name.lower() in ("nt", "hal") or (s.startswith("pdb symbols") and "private" not in s)

    @property
    def vendor(self) -> bool:
        s = self.symbols.lower()
        return ("export" in s or "no symbols" in s) and not self.microsoft


def _short(source: Optional[str]) -> str:
    if not source:
        return ""
    path, _, line = source.rpartition(":")
    name = re.split(r"[\\/]", path)[-1]
    return f"{name}:{line}"


def parse_frames(lines: Sequence[str]) -> List[Frame]:
    frames = []
    for line in lines:
        m = _FRAME.match(line.strip())
        if not m:
            continue
        site, source = m.group(3), None
        s = _SOURCE.match(site)
        if s:
            site, source = s.group(1), f"{s.group(2)}:{s.group(3)}"
        frames.append(Frame(int(m.group(1), 16), _hex(m.group(2)), site.strip(), source))
    return frames


def parse_modules(lines: Sequence[str]) -> List[Module]:
    out = []
    for line in lines:
        m = _LM.match(line.strip())
        if m:
            out.append(Module(m.group(3), _hex(m.group(1)), _hex(m.group(2)), m.group(4).strip(), m.group(5).strip()))
    return out


def parse_bugcheck(lines: Sequence[str]) -> Tuple[Optional[int], List[int]]:
    code, args = None, []
    for line in lines:
        m = re.search(r"Bugcheck code\s+([0-9a-f]+)", line, re.IGNORECASE)
        if m:
            code = int(m.group(1), 16)
        m = re.match(r"\s*Arguments\s+(.*)$", line, re.IGNORECASE)
        if m:
            args = [_hex(x) for x in m.group(1).split()]
    return code, args


def parse_analyze(lines: Sequence[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for line in lines:
        m = re.match(r"^([A-Z][A-Z0-9_]+)\s+\(([0-9a-f]+)\)\s*$", line.strip())
        if m and "name" not in out:
            out["name"] = m.group(1)
        m = re.match(r"^([A-Z_]+):\s+(.*)$", line.strip())
        if m and m.group(1) not in out:
            out[m.group(1)] = m.group(2).strip()
    return out


def parse_registers(lines: Sequence[str]) -> Dict[str, int]:
    regs = {}
    for name, value in re.findall(r"\b(r[a-z0-9]{1,2})=([0-9a-f]{16})\b", " ".join(lines), re.IGNORECASE):
        regs[name.lower()] = int(value, 16)
    return regs


def parse_qword(lines: Sequence[str]) -> Optional[int]:
    for line in lines:
        m = re.match(rf"^\s*{_ADDR}\s+({_ADDR})", line.strip(), re.IGNORECASE)
        if m:
            return _hex(m.group(1))
    return None


def parse_pte_valid(lines: Sequence[str]) -> Optional[bool]:
    text = " ".join(lines).lower()
    if "not valid" in text:
        return False
    if "pfn" in text:
        return True
    return None


@dataclass
class Resource:
    name: str
    owner: Optional[str]
    waiters: List[str] = field(default_factory=list)
    shared_waiters: int = 0


def parse_locks(lines: Sequence[str]) -> List[Resource]:
    """Resources from `!locks`: name, exclusive owner, threads waiting for exclusive access."""
    out: List[Resource] = []
    current: Optional[Resource] = None
    section = None
    for raw in lines:
        line = raw.strip()
        m = re.match(r"^Resource @ (.+?) \((0x[0-9a-f`]+)\)\s+(.*)$", line, re.IGNORECASE)
        if m:
            name = m.group(1) if "!" in m.group(1) else m.group(2)
            current = Resource(name, None)
            out.append(current)
            section = None
            continue
        if current is None:
            continue
        m = re.search(r"NumberOfSharedWaiters\s*=\s*(\d+)", line)
        if m:
            current.shared_waiters = int(m.group(1))
        if line.startswith("Threads:"):
            section = "owners"
            line = line[len("Threads:"):]
        elif line.lower().startswith("threads waiting on exclusive access"):
            section = "waiters"
            continue
        elif not re.match(r"^[0-9a-f]{8,16}", line):
            section = None if not line.startswith("Threads") else section
        if section == "owners":
            for thread, star in re.findall(r"([0-9a-f]{8,16})-[0-9a-f]+(<\*>)?", line, re.IGNORECASE):
                if star:
                    current.owner = thread.lower()
        elif section == "waiters":
            current.waiters += [t.lower() for t in re.findall(r"\b([0-9a-f]{12,16})\b", line, re.IGNORECASE)]
    return out


def _db_bytes(lines: Sequence[str]) -> bytes:
    return code_refs._db_bytes(lines)


@dataclass
class Report:
    title: str
    verdict: str = ""
    findings: List[str] = field(default_factory=list)
    next: List[str] = field(default_factory=list)


class Kernel:
    """The session, with what one triage has read so far."""

    def __init__(self, run: Callable[[str], List[str]]):
        self.run = run
        self.modules: List[Module] = []
        self.frames: List[Frame] = []
        self.code: Optional[int] = None
        self.args: List[int] = []
        self.analyze: Dict[str, str] = {}
        self.mini = False
        #: Stacks of other threads an analysis read (`!thread`), for the crash map.
        self.stacks: Dict[str, List[Frame]] = {}
        #: A lock cycle an analysis found: (thread, lock it holds, lock it waits for).
        self.cycle: List[Tuple[str, Optional[str], str]] = []
        #: What the crash map draws as memory, when an analysis measured it.
        self.memory: Optional[Dict[str, Any]] = None
        self._uf: Dict[str, List[Instruction]] = {}
        self._entry: Dict[str, Optional[int]] = {}
        self._loaded: set = set()

    # -- modules ------------------------------------------------------------------------

    def module_of(self, address: int) -> Optional[Module]:
        return next((m for m in self.modules if m.start <= address < m.end), None)

    def module_named(self, name: str) -> Optional[Module]:
        return next((m for m in self.modules if m.name.lower() == name.lower()), None)

    def _resolve(self, name: str) -> Optional[Module]:
        """The module, with its symbols loaded if `lm` still shows them deferred."""
        m = self.module_named(name)
        if m is not None and "deferred" in m.symbols.lower() and name.lower() not in self._loaded:
            self._loaded.add(name.lower())
            self.run(f"ld {m.name}")
            fresh = parse_modules(self.run(f"lm m {m.name}"))
            if fresh:
                m.symbols, m.path = fresh[0].symbols, fresh[0].path
        return m

    def yours(self, frame_or_module) -> bool:
        name = frame_or_module.module if isinstance(frame_or_module, Frame) else frame_or_module
        m = self._resolve(name) if name else None
        if m is not None and m.yours:
            return True
        if not any(x.yours for x in self.modules):
            return m is not None and m.vendor
        return False

    def describe(self, name: str) -> str:
        m = self.module_named(name)
        if m is None:
            return name
        if m.yours:
            return f"{m.name} (yours: its PDB is here)"
        if m.vendor:
            return f"{m.name} (another vendor's driver: no PDB)"
        return m.name

    # -- code ---------------------------------------------------------------------------

    def uf(self, function: str) -> List[Instruction]:
        if function not in self._uf:
            instrs = parse_instructions(self.run(f"uf {function}"))
            self._entry[function] = instrs[0].address if instrs else None
            self._uf[function] = sorted(instrs, key=lambda i: i.address)
        return self._uf[function]

    def before_return(self, frame: Frame, count: int = 12) -> List[Instruction]:
        """The instructions of `frame`'s function up to and including the call it is in."""
        instrs = self.uf(frame.function) if "!" in frame.site else []
        ret = self._site_address(frame)
        if instrs and ret is not None:
            upto = [i for i in instrs if i.address < ret]
            if upto and upto[-1].mnemonic == "call":
                return upto[-count:]
        lines = parse_instructions(self.run(f"ub {frame.site} L{count}"))
        return lines

    def _site_address(self, frame: Frame) -> Optional[int]:
        """The return address into `frame`'s function: its entry (from `uf`) plus the offset."""
        m = re.search(r"\+0x([0-9a-f]+)$", frame.site, re.IGNORECASE)
        if not m or "!" not in frame.site:
            return None
        self.uf(frame.function)
        entry = self._entry.get(frame.function)
        return entry + int(m.group(1), 16) if entry is not None else None

    def line_of(self, instrs: Sequence[Instruction], address: Optional[int] = None) -> Optional[str]:
        """file:line of the instruction at `address` (or the first), from `uf` with lines on."""
        for ins in instrs:
            if address is None or ins.address == address:
                return _short(ins.source) if ins.source else None
        return None

    def ln(self, address: int) -> Tuple[Optional[str], bool]:
        """(nearest symbol, exact) for an address."""
        lines = self.run(f"ln {_fmt(address)}")
        exact = any("exact matches" in x.lower() for x in lines)
        m = re.search(rf"\(({_ADDR})\)\s+(\S+)", " ".join(lines), re.IGNORECASE)
        if not m:
            return None, False
        name = m.group(2)
        return name, exact or (_hex(m.group(1)) == address and "+" not in name)

    def registers(self, frame: Frame) -> Dict[str, int]:
        return parse_registers(self.run(f".frame /r {frame.number:x}"))

    def qword(self, address: int) -> Optional[int]:
        return parse_qword(self.run(f"dq {_fmt(address)} L1"))

    def code_ranges(self, module: Module) -> List[Tuple[int, int]]:
        sections = code_refs.parse_code_sections(self.run(f"!dh -s {module.name}"))
        return [(module.start + va, size) for va, size in sections] or [(module.start, module.end - module.start)]

    def search_code(self, module: Module, needle: int) -> List[Instruction]:
        """Instructions in `module`'s code whose text carries `needle` (an address or a constant)."""
        low = f"{needle & 0xFFFFFFFF:08x}" if needle > 0xFFFFFFFF else f"{needle:x}"
        hits: List[Instruction] = []
        for start, size in self.code_ranges(module):
            hits += parse_instructions(self.run(f"# *{low}* {start:x} L?{size:x}"))
        return hits

    def function_at(self, address: int) -> Optional[str]:
        name, _ = self.ln(address)
        return _function(name) if name else None


def _call_target_address(ins: Instruction) -> Optional[int]:
    m = re.search(rf"\(({_ADDR})\)\s*$", ins.operands, re.IGNORECASE)
    if m and "ptr" not in ins.operands.lower():
        return _hex(m.group(1))
    m = _RAW_CALL.match(ins.operands.strip())
    return _hex(m.group(1)) if m else None


def _callee(ins: Instruction) -> str:
    """The api name a call or tail jmp goes to, or ''."""
    if ins.mnemonic not in ("call", "jmp"):
        return ""
    refs = ins.memrefs
    if refs and "!" in refs[0][0]:
        return _api(refs[0][0])
    m = re.match(r"^(\S+!\S+)\s+\(", ins.operands)
    return _api(m.group(1)) if m else ""


def _arg_source(instrs: Sequence[Instruction], reg: str) -> Optional[Instruction]:
    family = {"rcx": ("rcx", "ecx"), "rdx": ("rdx", "edx"), "r8": ("r8", "r8d"), "r9": ("r9", "r9d")}[reg]
    for ins in reversed(instrs[:-1]):
        first = ins.operands.split(",", 1)[0].strip().lower()
        if first in family:
            return ins
    return None


# -- analyses ------------------------------------------------------------------------------


_TRAP = re.compile(r"^nt!(Ki\w*(Fault|Trap|Exception)\w*|KiBugCheckDispatch|KeBugCheckEx|KeBugCheck2|"
                   r"MiSystemFault|MmAccessFault|KiDispatchException|RtlDispatchException)$", re.IGNORECASE)


def _after_trap(k: Kernel) -> List[Frame]:
    """The frames below the kernel's own fault and bugcheck handling: the code that faulted, then its callers."""
    last = -1
    for n, f in enumerate(k.frames):
        if _TRAP.match(f.function):
            last = n
    return k.frames[last + 1:]


def _first_yours(k: Kernel, frames: Sequence[Frame]) -> Optional[Frame]:
    return next((f for f in frames if k.yours(f)), None)


def analyze_code_corruption(k: Kernel) -> Optional[Report]:
    """An instruction fetch from nowhere, reached by a call in your code: did the call change?"""
    execute = k.code == 0x50 and len(k.args) > 1 and k.args[1] & 0x10
    bad_frame = next((f for f in k.frames if f.raw is not None), None)
    if bad_frame is None or k.module_of(bad_frame.raw) is not None:
        return None
    caller = next((f for f in k.frames if f.number > bad_frame.number), None)
    if caller is None or "!" not in caller.site:
        return None
    if not execute and k.code not in (0x1E, 0x7E, 0x3B, 0xD1, 0xA):
        return None
    bad = bad_frame.raw
    before = k.before_return(caller, 4)
    call = before[-1] if before and before[-1].mnemonic == "call" else None
    target = _call_target_address(call) if call else None
    report = Report(f"The CPU jumped to {_fmt(bad)}, which is in no module")
    where = k.line_of(k.uf(caller.function), call.address) if call else None
    lead = (f"`{caller.function}`" + (f" ({where})" if where else "") +
            f" calls `{_fmt(target) if target is not None else '?'}` there")
    # Which function does that target miss by one bit?
    near = []
    for bit in range(48):
        candidate = bad ^ (1 << bit)
        module = k.module_of(candidate)
        if module is None:
            continue
        name, exact = k.ln(candidate)
        if name and exact:
            near.append((bit, candidate, name))
    chk = _chkimg(k, caller.module, call)
    if target == bad and near:
        bit, intended, name = near[0]
        report.verdict = ("Not a bug in your source: the code in memory changed after it was loaded. "
                          "Look at the machine (memory test) before the code.")
        report.findings.append(
            f"{lead}, and that target is `{name}` ({_fmt(intended)}) with one bit flipped "
            f"(0x{1 << bit:x}). A compiler or linker does not make a call that lands one bit away from a "
            f"function; a changed bit in the loaded code does.")
        if chk:
            report.findings.append(chk)
        elif k.mini:
            report.findings.append(
                "This minidump cannot compare the whole code section with the file (`!chkimg` needs it), but the "
                "call above is the copy in memory, and the file's own call goes to the function it names.")
        report.findings.append(
            "Fix: nothing in the source of this call. Run a memory test on that machine (Windows Memory "
            "Diagnostic or MemTest86) and check whether other dumps from it crash in unrelated places. If "
            "something on the machine writes into loaded driver code, `!chkimg` on its other dumps shows it too.")
        report.next = [f"!chkimg -d -v {caller.module}", f"u {caller.function}"]
        return report
    if chk:
        report.verdict = "The code in memory is not the code in the file."
        report.findings.append(f"{lead}.")
        report.findings.append(chk)
        report.next = [f"!chkimg -d -v {caller.module}"]
        return report
    if target is not None and target != bad:
        report.findings.append(f"{lead}, but the CPU went to {_fmt(bad)}: a corrupted return address or "
                               "function pointer, or a stack overrun in the caller.")
        report.next = [f"dps {_fmt(k.frames[0].ret)}"]
        return report
    return None


def _chkimg(k: Kernel, module: str, call: Optional[Instruction]) -> Optional[str]:
    lines = k.run(f"!chkimg -d -v {module}")
    if any("error while accessing the image" in x.lower() for x in lines):
        return None
    diffs = []
    for n, line in enumerate(lines):
        m = code_refs._CHKIMG_AT.match(line)
        if m:
            pair = next((code_refs._CHKIMG_BYTES.search(x) for x in lines[n + 1:n + 3]
                         if code_refs._CHKIMG_BYTES.search(x)), None)
            diffs.append((_hex(m.group(1)), m.group(2), pair))
    if not diffs:
        return None
    address, where, pair = diffs[0]
    detail = ""
    if pair:
        old, new = pair.group(1).split(), pair.group(2).split()
        bits = sum(bin(int(a, 16) ^ int(b, 16)).count("1") for a, b in zip(old, new))
        detail = f": {' '.join(old)} in the file, {' '.join(new)} in memory" + (" (one bit)" if bits == 1 else "")
    inside = call is not None and call.address <= address < call.address + 5
    more = f" ({len(diffs)} places in all)" if len(diffs) > 1 else ""
    return (f"`!chkimg` agrees: {module} in memory differs from {module}.sys on disk at `{where}`{detail}{more}"
            + (", inside that call instruction." if inside else "."))


def analyze_irql(k: Kernel) -> Optional[Report]:
    if k.code not in (0xA, 0xD1) or len(k.args) < 2 or k.args[1] < 2:
        return None
    irql = k.args[1]
    ours = [f for f in k.frames if k.yours(f)]
    if not ours:
        return None
    level = {2: "DISPATCH_LEVEL", 1: "APC_LEVEL"}.get(irql, f"IRQL {irql}")
    report = Report(f"Pageable memory touched at {level} (IRQL {irql})")
    top = ours[0]
    before = k.before_return(top)
    call = before[-1] if before and before[-1].mnemonic == "call" else None
    api = _callee(call) if call else ""
    what = f"`{top.function}`" + (f" ({_short(top.source)})" if top.source else "")
    if api in _ALLOC:
        args = call_arguments(before)
        kind = args.get(1)
        paged = (kind in _PAGED_POOL_TYPES) if api != "exallocatepool2" else bool((kind or 0) & _POOL_FLAG_PAGED)
        if paged:
            what += (f" allocates paged pool (`{_call_name(call)}` with pool type {kind:#x}), which can fault, and a fault "
                     f"cannot be served at {level}")
        else:
            what += f" calls `{api}`"
    elif api:
        what += f" calls `{api}`, which touches pageable memory"
    else:
        what += " touches memory that was paged out"
    holder = None
    for frame in ours:
        instrs = k.uf(frame.function)
        ret = k._site_address(frame)
        if not instrs or ret is None:
            continue
        upto = [i for i in instrs if i.address < ret]
        if not upto or upto[-1].mnemonic != "call":
            continue
        held = None
        for ins in upto[:-1]:
            name = _callee(ins)
            if name in _RAISE:
                lock = _arg_source(upto[:upto.index(ins) + 1], "rcx")
                label = lock.memrefs[0][0] if lock is not None and lock.memrefs else None
                held = (_call_name(ins), ins, label)
            elif name in _LOWER:
                held = None
        if held:
            holder = (frame, upto[-1], held)
            break
    if holder:
        frame, call_ins, (shown, ins, label) = holder
        name = _api(shown)
        acquired = k.line_of(k.uf(frame.function), ins.address)
        called = k.line_of(k.uf(frame.function), call_ins.address)
        thing = f"{_RAISE[name]} `{label}`" if label else _RAISE[name]
        report.verdict = f"Fix `{frame.function}`: it calls into pageable code while it holds a {_RAISE[name]}."
        report.findings.append(
            f"`{frame.function}` takes the {thing} (`{shown}`" + (f", {acquired}" if acquired else "") +
            f") and, still holding it, calls `{_call_name(call_ins)}`"
            + (f" ({called})" if called else "") + f". That raises IRQL to {level} for everything it calls.")
        report.findings.append(what + ".")
        report.findings.append(
            f"Fix: in `{frame.function}`, release the lock before that call (copy what you need out first), or "
            "make the callee safe at DISPATCH_LEVEL (non-paged pool: `ExAllocatePool2(POOL_FLAG_NON_PAGED, ...)`).")
        report.next = [f"uf {frame.function}", f"uf {top.function}"]
        return report
    if any(f.function.lower().startswith("nt!ki") and "dpc" in f.function.lower() for f in k.frames):
        report.verdict = f"Fix `{top.function}`: it runs in a DPC, at DISPATCH_LEVEL."
        report.findings.append(what + ". It runs as a DPC, where IRQL is DISPATCH_LEVEL.")
        report.next = [f"uf {top.function}"]
        return report
    report.verdict = f"Look at `{top.function}` and what raised IRQL before it was called."
    report.findings.append(what + f". The bugcheck says IRQL was {irql}; none of your frames visibly raised it.")
    report.next = [f"uf {top.function}", "!irql"]
    return report


def _call_name(ins: Instruction) -> str:
    refs = ins.memrefs
    if refs and "!" in refs[0][0]:
        module, _, name = refs[0][0].partition("!")
        return name[len("_imp_"):] if name.startswith("_imp_") else refs[0][0]
    m = re.match(r"^(\S+!\S+)", ins.operands)
    return m.group(1) if m else ins.operands


def _deref_source(k: Kernel, frame: Frame, ins: Instruction) -> Optional[Tuple[int, str]]:
    """(value, how) of what `ins` loads, from the frame's saved registers or a global."""
    ops = ins.operands.split(",", 1)
    if len(ops) != 2:
        return None
    src = ops[1].strip().lower()
    refs = ins.memrefs
    if ins.mnemonic == "mov" and refs and "ptr" in src:
        value = k.qword(refs[0][1])
        return (value, refs[0][0]) if value is not None else None
    m = re.match(r"^qword ptr \[(r[a-z0-9]+)(?:\+([0-9a-f]+)h?)?\]$", src)
    if ins.mnemonic == "mov" and m and m.group(1) in _NONVOLATILE:
        regs = k.registers(frame)
        base = regs.get(m.group(1))
        if base is None:
            return None
        address = base + (int(m.group(2), 16) if m.group(2) else 0)
        value = k.qword(address)
        if value is None:
            return None
        name, _ = k.ln(address)
        return value, (name or _fmt(address))
    if ins.mnemonic == "mov" and src in _NONVOLATILE:
        value = k.registers(frame).get(src)
        return (value, src) if value is not None else None
    return None


def analyze_pool(k: Kernel) -> Optional[Report]:
    free = next((f for f in k.frames if _api(f.function) in _POOL_FREE), None)
    if free is None and k.code not in _POOL_CODES:
        return None
    caller = _first_yours(k, [f for f in k.frames if free is None or f.number > free.number])
    if caller is None:
        return None
    before = k.before_return(caller)
    call = before[-1] if before and before[-1].mnemonic == "call" else None
    if call is None or _callee(call) not in _POOL_FREE:
        return None
    src = _arg_source(before, "rcx")
    loaded = _deref_source(k, caller, src) if src is not None else None
    if not loaded:
        return None
    block, held_in = loaded
    expected_tag = call_arguments(before).get(2)
    span = 0x70
    data = _db_bytes(k.run(f"db {_fmt(block - span)} L{span:x}"))
    if len(data) < span:
        return None
    header = data[-0x10:]
    tag = header[4:8]
    expected = expected_tag.to_bytes(4, "little") if expected_tag is not None else None
    ok_header = expected is not None and tag == expected
    where = k.line_of(k.uf(caller.function), call.address) or _short(caller.source)
    report = Report("A pool block's header was overwritten before it was freed")
    lead = (f"`{caller.function}`" + (f" ({where})" if where else "") +
            f" frees {_fmt(block)} (from `{held_in}`" +
            (f", tag '{expected.decode('latin-1')}'" if expected else "") + ")")
    if ok_header:
        return None
    shown = header[:8].decode("latin-1")
    lead += (f", but the 16-byte pool header in front of it holds `{_printable(header)}` instead of its tag, "
             "so the free walks bad pointers and faults. The free is where the damage was found, not where it was done.")
    report.findings.append(lead)
    # The text that runs into that header, and where it starts: the block in front of it.
    wide = 0x100
    before_bytes = _db_bytes(k.run(f"db {_fmt(block - wide)} L{wide:x}"))
    report.verdict = "Find who overruns the block in front of the freed one."
    if len(before_bytes) == wide:
        head = wide - 0x10
        end = head
        while end < wide and 0x20 <= before_bytes[end] < 0x7f:
            end += 1
        start = head
        while start > 0 and 0x20 <= before_bytes[start - 1] < 0x7f:
            start -= 1
        if end > head and head - start >= 8:
            capacity = head - start
            text = before_bytes[start:end]
            terminated = end < wide and before_bytes[end] == 0
            over = (end - head) + (1 if terminated else 0)
            shown = text.decode("ascii")
            if len(shown) > 100:
                shown = shown[:100] + "..."
            prev_header = before_bytes[start - 0x10:start] if start >= 0x10 else b""
            tag = prev_header[4:8].decode("latin-1") if _looks_like_header(prev_header) else None
            report.findings.append(
                f"The text in that header continues the block in front of it, which starts at "
                f"{_fmt(block - wide + start)}" + (f" (tag '{tag}')" if tag else "") + f" and holds {capacity:#x} bytes: "
                f"`{shown}` is {len(text) + (1 if terminated else 0)} bytes" + (" with its terminator" if terminated else "")
                + f", {over} past the end of that block." +
                ("" if tag or start < 0x10 else " Its own header is text too, so the same overrun happened to the "
                 "block before it: every block of this kind overruns its neighbour."))
            k.memory = {
                "kind": "overrun", "base": f"0x{block - wide + start:x}",
                "block": {"offset": 0, "size": capacity,
                          "label": "the block in front" + (f" (tag '{tag}')" if tag else "")},
                "header": {"offset": capacity, "size": 0x10, "address": f"0x{block - 0x10:x}",
                           "label": "freed block's pool header", "damaged": True},
                "next": {"offset": capacity + 0x10, "size": 0x20, "label": "the freed block"},
                "write": {"offset": 0, "size": len(text) + (1 if terminated else 0), "text": shown,
                          "evidence": "dump", "label": "the text found in memory"},
            }
            if tag:
                owner = None
                for m in k.modules:
                    if k.yours(m.name):
                        owner = _tag_allocations(k, m, int.from_bytes(tag.encode("latin-1"), "little"))
                        if owner:
                            break
                if owner:
                    report.findings.append(owner)
            writer = _who_wrote_text(k, text)
            if writer:
                report.findings.append(writer)
                report.verdict = ("Fix the copy that overruns the block in front of the freed one (below), "
                                  "not the free.")
            report.findings.append(
                f"Fix: bound that copy to the block's size ({capacity:#x} bytes here) or allocate for the longest "
                "text. Driver Verifier with special pool on your driver stops at the overrunning write itself.")
    report.next = [f"!pool {_fmt(block)}", f"db {_fmt(block - 0x100)} L110"]
    return report


def _printable(data: bytes) -> str:
    return re.sub(rb"[^\x20-\x7e]", b".", data).decode("ascii")


def _looks_like_header(chunk: bytes) -> bool:
    if len(chunk) < 16:
        return False
    tag = chunk[4:8]
    return (chunk[0] == 0 or chunk[1] == 0) and 0 < chunk[2] < 0x80 and all(0x20 < b < 0x7f for b in tag) \
        and chunk[8:16] == b"\x00" * 8


def _tag_allocations(k: Kernel, module: Module, tag: int) -> Optional[str]:
    for hit in k.search_code(module, tag):
        if f"{tag:x}" not in hit.operands.lower():
            continue
        function = k.function_at(hit.address)
        if not function:
            continue
        instrs = k.uf(function)
        after = [i for i in instrs if i.address >= hit.address]
        call = next((i for i in after[:8] if i.mnemonic == "call"), None)
        if call is None or _callee(call) not in _ALLOC:
            continue
        upto = [i for i in instrs if i.address <= call.address]
        args = call_arguments(upto)
        size = args.get(2)
        line = k.line_of(instrs, call.address)
        tag_text = tag.to_bytes(4, "little").decode("latin-1")
        return (f"Your `{function}`" + (f" ({line})" if line else "") + f" allocates the '{tag_text}' blocks"
                + (f", {size:#x} bytes each" if size is not None else "") + ".")
    return None


def _who_wrote_text(k: Kernel, text: bytes) -> Optional[str]:
    runs = code_refs._text_runs(text, 12)
    if not runs:
        return None
    needle = runs[0][:16].replace('"', "")
    for module in k.modules:
        if not k.yours(module.name):
            continue
        found = k.run(f's -a {_fmt(module.start)} L?{module.end - module.start:x} "{needle}"')
        hit = next((m for m in (re.match(rf"^({_ADDR})\s", x.strip(), re.IGNORECASE) for x in found) if m), None)
        if not hit:
            continue
        address = _hex(hit.group(1))
        name, _ = k.ln(address)
        label = _function(name) if name else _fmt(address)
        users = []
        for ins in k.search_code(module, address):
            function = k.function_at(ins.address)
            if not function:
                continue
            instrs = k.uf(function)
            after = [i for i in instrs if i.address > ins.address]
            call = next((i for i in after[:6] if i.mnemonic == "call"), None)
            reg = ins.operands.split(",", 1)[0].strip().lower()
            position = next((n for n, r in enumerate(_ARG_REGS, 1) if reg in (r, r.replace("r", "e", 1))), None)
            line = k.line_of(instrs, call.address if call else ins.address)
            target = _call_name(call) if call else None
            if target:
                users.append(f"`{function}`" + (f" ({line})" if line else "") + f" passes it" +
                             (f" as argument {position}" if position else "") + f" to `{target}`")
            else:
                users.append(f"`{function}`" + (f" ({line})" if line else "") + " uses it")
        text_where = f"`{label}` in {module.name}"
        if users:
            return (f"That text is {text_where}: " + "; ".join(users[:3]) +
                    ". Read that callee: it copies the text into the block without bounding it to the block's size.")
        return f"That text is {text_where}; whatever copies it into those blocks writes past their end."
    return None


def analyze_bad_pointer(k: Kernel) -> Optional[Report]:
    """A read or write of an address that is not mapped, with your driver passing it down."""
    if k.code not in (0x50, 0x1E, 0x7E, 0x3B, 0xD1, 0xA) or not k.args:
        return None
    bad = k.args[0] if k.code in (0x50, 0xD1, 0xA) else None
    if bad is None:
        return None
    below = _after_trap(k)
    top = below[0] if below else None
    if top is None or "!" not in top.site:
        return None
    if k.yours(top):
        return None   # your own code faulting: the stack already says where
    caller = _first_yours(k, [f for f in k.frames if f.number > top.number])
    if caller is None:
        return None
    regs = k.registers(top)
    page = bad & ~0xFFF
    passed = None
    for reg in _ARG_REGS:
        value = regs.get(reg)
        if value is not None and (value & ~0xFFF) == page or (value is not None and 0 <= bad - value < 0x100000):
            passed = reg
            break
    before = k.before_return(caller)
    if passed is None or not before or before[-1].mnemonic != "call":
        return None
    src = _arg_source(before, passed)
    if src is None or not src.memrefs or src.mnemonic != "mov":
        return None
    global_address, label = src.memrefs[0][1], src.memrefs[0][0]
    valid = parse_pte_valid(k.run(f"!pte {_fmt(bad)}"))
    position = _ARG_REGS.index(passed) + 1
    owner = k.describe(top.module)
    where = k.line_of(k.uf(caller.function), before[-1].address) or _short(caller.source)
    report = Report(f"{top.module} faulted on an address your driver handed it")
    report.findings.append(
        f"`{top.site}` in {owner} faulted reading {_fmt(bad)}" +
        (", which is not mapped (`!pte`: not valid)" if valid is False else "") + ". "
        f"Your `{caller.function}`" + (f" ({where})" if where else "") +
        f" passed it as argument {position}, loaded from `{label}`. {top.module} only used what it was given.")
    module = k.module_of(global_address) or k.module_named(caller.module)
    releases, stores = [], []
    if module is not None:
        for hit in k.search_code(module, global_address):
            function = k.function_at(hit.address)
            if not function:
                continue
            instrs = k.uf(function)
            first = hit.operands.split(",", 1)[0].strip().lower()
            if hit.mnemonic == "mov" and "ptr" in first and f"{global_address & 0xFFFFFFFF:08x}" in first.replace("`", ""):
                stores.append((function, hit))
                continue
            after = [i for i in instrs if i.address > hit.address][:6]
            dest = first
            for ins in after:
                name = _callee(ins)
                if name in _RELEASE:
                    regs_in = {r for r in _ARG_REGS}
                    if dest in regs_in or dest in ("ecx", "edx", "r8d", "r9d"):
                        releases.append((function, ins, _call_name(ins)))
                    break
                if ins.operands.split(",", 1)[0].strip().lower() == dest:
                    break
    for function, ins, shown in releases:
        name = _api(shown)
        later_store = any(f == function and h.address > ins.address for f, h in stores)
        line = k.line_of(k.uf(function), ins.address)
        report.findings.append(
            f"`{function}`" + (f" ({line})" if line else "") + f" passes `{label}` to `{shown}` ({_RELEASE[name]} it)"
            + ("" if later_store else f" and does not clear `{label}` afterwards") + ".")
        if not later_store:
            report.verdict = (f"Fix `{function}`: after it {_RELEASE[name]} `{label}`, `{caller.function}` "
                              f"still hands the old address to {top.module}.")
    if stores:
        report.findings.append("`" + label + "` is set in " + ", ".join(
            f"`{f}`" + (f" ({k.line_of(k.uf(f), h.address)})" if k.line_of(k.uf(f), h.address) else "")
            for f, h in stores[:3]) + ".")
    if releases and report.verdict:
        report.findings.append(
            f"Fix: clear `{label}` when it is released, and make `{caller.function}` check it (or stop that "
            "thread first, then release). Synchronize the two if they run on different threads. "
            f"{top.module} is not the place to fix.")
    else:
        report.verdict = (f"Look at where `{label}` stops being valid: {top.module} only read the address "
                          f"`{caller.function}` passed it.")
    report.next = [f"!pte {_fmt(bad)}", f"uf {caller.function}"]
    return report


def analyze_hang(k: Kernel) -> Optional[Report]:
    if k.code not in _HANG_CODES:
        return None
    report = Report("A hang dump: the machine was stopped from outside")
    if k.code == 0x80:
        status = k.args[1] if len(k.args) > 1 else 0
        hardware = status & 0xC0
        report.findings.append(
            "Bugcheck 0x80 (NMI_HARDWARE_FAILURE) is what Windows reports for any NMI, including one sent on "
            "purpose to dump a machine that stopped responding (a hypervisor's inject-NMI, a server's NMI "
            "button or BMC)." + ("" if hardware else
                                f" Its status byte ({status:#x}) has neither the parity error (0x80) nor the "
                                "I/O check (0x40) bit set, so no hardware reported an error.") +
            " The CPU that took the NMI and the module `!analyze` names are not the cause; what the other "
            "threads were waiting for is.")
    else:
        report.findings.append("The machine was stopped on purpose to take this dump; look at what threads "
                               "were waiting for, not at the bugcheck itself.")
    resources = parse_locks(k.run("!locks")) if not k.mini else []
    if k.mini:
        report.verdict = "This minidump cannot show the hang. Take a kernel memory dump the same way."
        report.findings.append(
            "This is a minidump: it holds the one CPU that took the NMI, not the other threads, their stacks "
            "or the locks they hold, so it cannot show what hung. Set the machine to write a kernel memory "
            "dump (System Properties > Startup and Recovery, or CrashDumpEnabled=2) and take the NMI dump "
            "again; then this triage reads the lock owners and waiters.")
        return report
    owner_of = {r.name: r.owner for r in resources if r.owner}
    waits = {}
    for r in resources:
        for t in r.waiters:
            waits[t] = r.name
    cycle = _resource_cycle(owner_of, waits)
    if not cycle:
        if resources:
            report.findings.append(f"`!locks`: {len(resources)} resources held, no thread waits for one in a cycle.")
        report.verdict = "No lock cycle: look at the threads blocked in your driver (`!stacks 2 <driver>`)."
        report.next = ["!locks", "!running -it"]
        return report
    held = {owner: name for name, owner in owner_of.items()}
    k.cycle = [(t, held.get(t), waits[t]) for t in cycle]
    parts = []
    for thread in cycle:
        frames = parse_frames(_thread_frames(k.run(f"!thread {thread}")))
        k.stacks[thread] = frames
        top = _first_yours(k, frames)
        where = top.where() if top else "?"
        start = next((f.function for f in reversed(frames) if k.yours(f)), None)
        parts.append(f"thread {thread}" + (f" (`{start}`)" if start else "") +
                     f" holds `{held.get(thread, '?')}` and waits for `{waits[thread]}` in {where}")
    report.verdict = "A deadlock between your own locks: two threads take them in opposite orders."
    report.findings.append("Deadlock: " + "; ".join(parts) + ". Neither can go on.")
    blocked = sum(r.shared_waiters for r in resources if r.name in waits.values())
    others = sorted({t for r in resources for t in r.waiters} - set(cycle))
    if blocked or others:
        report.findings.append(f"{blocked + len(others)} more threads wait behind them for these locks.")
    names = sorted({held.get(t, "?") for t in cycle})
    report.findings.append(
        f"Fix: take {' and '.join(f'`{n}`' for n in names)} in one fixed order everywhere (or never hold one "
        "while taking the other).")
    report.next = [f"!thread {t}" for t in cycle] + ["!locks"]
    return report


def _thread_frames(lines: Sequence[str]) -> List[str]:
    """`!thread` stack lines (Child-SP RetAddr : args : Call Site) as `kn`-like lines."""
    out = []
    n = 0
    for line in lines:
        m = re.match(rf"^\s*{_ADDR}\s+({_ADDR})\s+:.*:\s+(.+)$", line.strip(), re.IGNORECASE)
        if m:
            out.append(f"{n:02x} 0000000000000000 {m.group(1)} {m.group(2)}")
            n += 1
    return out


def _resource_cycle(owner_of: Dict[str, str], waits: Dict[str, str]) -> List[str]:
    for start in waits:
        seen = [start]
        thread = start
        while True:
            resource = waits.get(thread)
            owner = owner_of.get(resource) if resource else None
            if owner is None:
                break
            if owner == start:
                return seen
            if owner in seen:
                break
            seen.append(owner)
            thread = owner
    return []


# -- driver ------------------------------------------------------------------------------------


ANALYSES = (analyze_hang, analyze_code_corruption, analyze_irql, analyze_pool, analyze_bad_pointer)


def collect(k: Kernel) -> None:
    k.code, k.args = parse_bugcheck(k.run(".bugcheck"))
    k.analyze = parse_analyze(k.run("!analyze -v"))
    k.modules = parse_modules(k.run("lm"))
    k.frames = parse_frames(k.run("kn 40"))
    target = " ".join(k.run("||")).lower()
    # A minidump calls itself a "Kernel triage dump" (or mini/small dump); a kernel dump a "bitmap" or "full" one.
    k.mini = any(word in target for word in ("mini", "small", "triage dump"))


def render(k: Kernel, report: Optional[Report]) -> str:
    name = k.analyze.get("name", "")
    head = f"## Kernel triage: {name} (0x{k.code:x})" if k.code is not None else "## Kernel triage"
    out = [head]
    if k.args:
        out.append("Arguments: " + " ".join(_fmt(a) for a in k.args) + (" (minidump)" if k.mini else ""))
    ours = sorted({m.name for m in k.modules if m.yours})
    vendors = sorted({f.module for f in k.frames if f.module and (m := k.module_named(f.module)) and m.vendor})
    if ours or vendors:
        out.append("Drivers: " + ", ".join([f"{n} (yours: its PDB is here)" for n in ours] +
                                         [f"{n} (another vendor's: no PDB)" for n in vendors if n not in ours]))
    out.append("")
    if report:
        out.append(f"### {report.title}")
        if report.verdict:
            out.append(f"**{report.verdict}**")
        out.append("")
        out += [f"- {x}" for x in report.findings]
        out.append("")
    else:
        top = _first_yours(k, k.frames)
        out.append("### What the stack says")
        out.append(f"- The first frame in your code: {top.where()}." if top else
                   "- No frame of a driver you have a PDB for is on the faulting stack.")
        out.append("")
    out.append("### Stack (yours marked `>`)")
    for f in k.frames[:24]:
        mark = ">" if k.yours(f) else " "
        out.append(f"    {mark} {f.number:02x} {f.site}" + (f"  [{_short(f.source)}]" if f.source else ""))
    out.append("")
    nexts = (report.next if report else []) + ["!analyze -v"]
    out.append("### Next")
    out.append("Commands that show the evidence: " + ", ".join(f"`{c}`" for c in dict.fromkeys(nexts)) + ".")
    return "\n".join(out) + "\n"


def triage_kernel(session, timeout: int) -> str:
    return render(*run_kernel_triage(session, timeout))


def _from_symbol_cache(m: Module) -> bool:
    """A private PDB the debugger fetched into its symbol cache is Microsoft's (Wdf01000 ships
    one), not the driver being debugged."""
    return bool(re.search(r"symcache|symbolcache|[\\/]sym[\\/]|symstore", m.path or "", re.I))


def picture(k: Kernel, report: Optional[Report]) -> dict:
    """What the crash map draws: the faulting stack, the stacks an analysis read, and the
    report's sentences (see :mod:`crash_map`)."""
    name = k.analyze.get("name", "")
    code = f"0x{k.code:x}" if k.code is not None else "?"

    def frames(stack: Sequence[Frame]) -> list:
        return [{"name": f.site, "source": f.source, "user": k.yours(f), "module": f.module} for f in stack[:40]]

    # In a hang the bug check was asked for (a watchdog, a manual crash): its stack is not
    # where it broke, the lock cycle is.
    threads = [{"ids": [], "aliases": [], "title": "bug check stack" if k.cycle else "faulting stack",
                "label": (name or "bug check") + (": the machine was stopped, the hang is elsewhere" if k.cycle else ""),
                "event": not k.cycle, "important": True, "frames": frames(k.frames)}]
    for thread, stack in k.stacks.items():
        threads.append({"ids": [], "aliases": [f"thread {thread}".lower()], "title": f"thread {thread}",
                        "label": "named by the analysis", "important": True, "frames": frames(stack)})
    links, sequence = [], []
    index = {thread: n + 1 for n, thread in enumerate(k.stacks)}
    for thread, holds, waits_for in k.cycle:
        stack = k.stacks.get(thread, [])
        mine = [f for f in stack if k.yours(f)]
        if not mine:
            continue
        top, start = mine[0], mine[-1]
        if holds:
            links.append({"thread": index[thread], "function": start.site, "object": holds, "kind": "holds",
                          "evidence": "dump", "text": f"thread {thread} holds {holds} (`!locks`)"})
        links.append({"thread": index[thread], "function": top.site, "object": waits_for, "kind": "waits for",
                      "evidence": "dump", "text": f"thread {thread} waits for {waits_for} (`!locks`)"})
    if k.cycle:
        for thread, holds, _ in k.cycle:
            mine = [f for f in k.stacks.get(thread, []) if k.yours(f)]
            if holds and mine:
                sequence.append({"text": f"Thread {thread} takes {holds} in {mine[-1].function}.",
                                 "frames": [[index[thread], mine[-1].site]], "objects": [holds], "kinds": ["holds"],
                                 "source": mine[-1].source})
        for n, (thread, _, waits_for) in enumerate(k.cycle):
            mine = [f for f in k.stacks.get(thread, []) if k.yours(f)]
            other = k.cycle[(n + 1) % len(k.cycle)][0]
            if mine:
                sequence.append({"text": f"Thread {thread} then asks for {waits_for} in {mine[0].function}, but "
                                         f"thread {other} holds it, so it waits.",
                                 "frames": [[index[thread], mine[0].site]], "objects": [waits_for],
                                 "kinds": ["waits for"], "source": mine[0].source})
    facts = [f"Bug check {name} ({code})" + (", arguments " + " ".join(_fmt(a) for a in k.args) if k.args else "")
             + (". This is a minidump: only the CPU that stopped is in it." if k.mini else ".")]
    blamed = k.analyze.get("MODULE_NAME") or k.analyze.get("IMAGE_NAME")
    if blamed:
        facts.append(f"`!analyze -v` blames {blamed}" + (f" ({k.analyze['SYMBOL_NAME']})" if k.analyze.get("SYMBOL_NAME") else "")
                     + "; the triage reads past that to what led there.")
    findings = list(report.findings) + ([report.verdict] if report.verdict else []) if report else []
    top = _first_yours(k, k.frames)
    return {
        "title": (report.title if report else f"{name or 'Bug check'} ({code})"),
        "platform": "windows-kernel",
        "thread_count": len(threads),
        "user_modules": sorted({m.name for m in k.modules if m.yours and not _from_symbol_cache(m)}),
        "facts": facts,
        "findings": findings,
        "notes": [] if report else ([f"The first frame in your code: {top.where()}."] if top else
                                    ["No frame of a driver you have a PDB for is on the faulting stack."]),
        "warnings": [],
        "threads": threads,
        "links": links,
        "sequence": sequence,
        "memory": k.memory,
        "process": None,
        "modules": [{"name": m.name, "kind": "yours" if m.yours and not _from_symbol_cache(m) else "vendor" if m.vendor else "system",
                     "side": "kernel"} for m in k.modules],
    }


def run_kernel_triage(session, timeout: int) -> Tuple[Kernel, Optional[Report]]:
    def run(command: str) -> List[str]:
        return _clean(session.send_command(command, timeout=timeout))

    k = Kernel(run)
    try:
        run(".lines -e")
        collect(k)
        report = None
        for analysis in ANALYSES:
            try:
                report = analysis(k)
            except Exception:  # pragma: no cover - one failed reading must not lose the others
                report = None
            if report:
                break
    finally:
        try:
            run(".lines -d")
        except Exception:  # pragma: no cover
            pass
    return k, report
