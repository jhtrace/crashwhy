"""Triage of a Linux kernel crash dump (vmcore), on drgn.

The kernel tells us *where* it stopped (the oops, the soft lockup, the hung task). This module
works out *why*: it reads the dump through drgn and the code of the modules that are ours (the
.ko files with debug info next to the dump) through ``objdump -dr``, whose relocations name
every global and function an instruction refers to. From those two it answers the questions a
person would ask next:

- a bad pointer: where it was loaded from, who cleared or freed it, what text it holds and
  which code writes that text;
- a jump into nowhere: a direct call whose offset is one bit off (and our code that writes
  into code), or a function pointer into a module that has been unloaded, and the module that
  registered it without unregistering;
- a hang: the spin locks and mutexes each stuck task waits for, who holds them, cycles
  (deadlocks), owners that have exited (and the path that returns without unlocking).

The result is Markdown: the most likely cause first, then the evidence, then the stacks.
"""

from __future__ import annotations

import os
import re
import struct
import subprocess
from typing import Dict, List, Optional, Tuple

import drgn
from drgn import FaultError, Object
from drgn.helpers.linux.cpumask import for_each_possible_cpu
from drgn.helpers.linux.locking import mutex_owner
from drgn.helpers.linux.pid import for_each_task
from drgn.helpers.linux.printk import get_dmesg
from drgn.helpers.linux.sched import cpu_curr, task_state_to_char

try:
    from drgn.helpers.linux.slab import slab_object_info
except ImportError:  # pragma: no cover - very old drgn
    slab_object_info = None

MAX_TASK_FRAMES = 14
LOCK_FUNCS_SPIN = ("_raw_spin_lock", "_raw_spin_lock_irq", "_raw_spin_lock_irqsave",
                   "_raw_spin_lock_bh", "queued_spin_lock_slowpath")
UNLOCK_FUNCS_SPIN = ("_raw_spin_unlock", "_raw_spin_unlock_irq", "_raw_spin_unlock_irqrestore",
                     "_raw_spin_unlock_bh")
MUTEX_LOCK = ("mutex_lock", "mutex_lock_interruptible", "mutex_lock_killable", "mutex_lock_nested")
MUTEX_UNLOCK = ("mutex_unlock",)
FREE_FUNCS = ("kfree", "kvfree", "kmem_cache_free", "vfree", "kfree_sensitive")


def _hex(v):
    return "0x%x" % v


def _printable(b):
    return all(32 <= c < 127 for c in b)


# ---------------------------------------------------------------------------- static code

class Insn:
    __slots__ = ("off", "end", "mnem", "ops", "relocs", "target", "func")

    def __init__(self, func, off, mnem, ops):
        self.func = func
        self.off = off
        self.end = off
        self.mnem = mnem
        self.ops = ops
        self.relocs: List[Tuple[int, str, str]] = []  # (offset, type, symbol+addend)
        self.target = None  # local jump/call target offset inside the section

    @property
    def sym(self):
        """The symbol the instruction refers to, without the addend."""
        if not self.relocs:
            return None
        return re.split(r"[+-]0x", self.relocs[0][2])[0]

    @property
    def addend(self):
        if not self.relocs:
            return 0
        m = re.search(r"([+-])0x([0-9a-f]+)$", self.relocs[0][2])
        return (int(m.group(2), 16) * (1 if m.group(1) == "+" else -1)) if m else 0

    def is_call(self):
        return self.mnem.startswith("call")

    def callee(self):
        """Name of the function a call (or tail jump) goes to."""
        if self.is_call() or self.mnem == "jmp":
            if self.sym and self.relocs[0][1] in ("R_X86_64_PLT32", "R_X86_64_PC32"):
                return self.sym
            if self.target is not None and self.func.module:
                f = self.func.module.function_at(self.func.section, self.target)
                if f and f.start == self.target and f is not self.func:
                    return f.name
        return None

    def dest(self):
        return self.ops.split(",", 1)[0].strip()

    def src(self):
        parts = self.ops.split(",", 1)
        return parts[1].strip() if len(parts) > 1 else ""


class Function:
    def __init__(self, module, section, name, start):
        self.module = module
        self.section = section
        self.name = name
        self.start = start
        self.end = start
        self.insns: List[Insn] = []

    def index_of(self, off):
        for i, x in enumerate(self.insns):
            if x.off <= off < x.end or x.off == off:
                return i
        return None


INSN_RE = re.compile(r"^\s*([0-9a-f]+):\s+(.*)$")
RELOC_RE = re.compile(r"^\s*([0-9a-f]+):\s+(R_X86_64_\w+)\s+(\S+)")
FUNC_RE = re.compile(r"^([0-9a-f]+) <([^>]+)>:$")
SECTION_RE = re.compile(r"^Disassembly of section (\S+):")
LOCAL_TARGET = re.compile(r"^([0-9a-f]+) <([^>+]+)(?:\+0x[0-9a-f]+)?>$")


class KoFile:
    """One of our .ko files: its functions (from objdump -dr) and its sections' bytes."""

    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)[:-3].replace("-", "_")
        self.functions: Dict[str, Function] = {}
        self.by_section: Dict[str, List[Function]] = {}
        self.sections: Dict[str, bytes] = {}
        self.symbols: List[Tuple[str, str, int, int]] = []  # (name, section, value, size)
        self._read_elf()
        self._disassemble()

    def _read_elf(self):
        with open(self.path, "rb") as f:
            data = f.read()
        if data[:4] != b"\x7fELF" or data[4] != 2:
            return
        shoff, = struct.unpack_from("<Q", data, 0x28)
        shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 0x3A)
        heads = []
        for i in range(shnum):
            name, typ, _flags, _addr, off, size, link = struct.unpack_from(
                "<IIQQQQI", data, shoff + i * shentsize)
            heads.append((name, typ, off, size, link))
        strtab = heads[shstrndx]
        names = []
        for name, typ, off, size, link in heads:
            end = data.index(b"\0", strtab[2] + name)
            names.append(data[strtab[2] + name:end].decode("ascii", "replace"))
        for i, (name, typ, off, size, link) in enumerate(heads):
            if typ != 8:  # not NOBITS
                self.sections[names[i]] = data[off:off + size]
            if typ == 2:  # SYMTAB
                str_off = heads[link][2]
                for k in range(size // 24):
                    st_name, st_info, _o, st_shndx, st_value, st_size = struct.unpack_from(
                        "<IBBHQQ", data, off + k * 24)
                    if not st_name or st_shndx == 0 or st_shndx >= len(names):
                        continue
                    end = data.index(b"\0", str_off + st_name)
                    sname = data[str_off + st_name:end].decode("ascii", "replace")
                    self.symbols.append((sname, names[st_shndx], st_value, st_size))

    def has_debug_info(self):
        return ".debug_info" in self.sections

    def _disassemble(self):
        try:
            text = subprocess.run(["objdump", "-dr", "-M", "intel", "--no-show-raw-insn", self.path],
                                  capture_output=True, text=True, timeout=120).stdout
        except (OSError, subprocess.TimeoutExpired):
            return
        section = None
        func = None
        last = None
        for line in text.splitlines():
            m = SECTION_RE.match(line)
            if m:
                section = m.group(1)
                func = None
                continue
            m = FUNC_RE.match(line)
            if m:
                func = Function(self, section, m.group(2), int(m.group(1), 16))
                if not func.name.startswith("__pfx_"):
                    self.functions.setdefault(func.name, func)
                self.by_section.setdefault(section, []).append(func)
                last = None
                continue
            if func is None:
                continue
            m = RELOC_RE.match(line)
            if m and last is not None:
                last.relocs.append((int(m.group(1), 16), m.group(2), m.group(3)))
                continue
            m = INSN_RE.match(line)
            if m:
                body = m.group(2).strip()
                parts = body.split(None, 1)
                mnem = parts[0] if parts else ""
                if mnem in ("lock", "rep", "repz", "repnz", "notrack", "bnd", "cs", "ds") and len(parts) > 1:
                    more = parts[1].split(None, 1)
                    mnem = more[0]
                    parts = [mnem] + more[1:]
                ops = parts[1] if len(parts) > 1 else ""
                ops = re.sub(r"\s+#.*$", "", ops)
                insn = Insn(func, int(m.group(1), 16), mnem, ops)
                if last is not None:
                    last.end = insn.off
                if mnem.startswith(("j", "call")):
                    t = LOCAL_TARGET.match(ops.strip())
                    if t:
                        insn.target = int(t.group(1), 16)
                func.insns.append(insn)
                last = insn
        for funcs in self.by_section.values():
            funcs.sort(key=lambda f: f.start)
            for i, f in enumerate(funcs):
                f.end = funcs[i + 1].start if i + 1 < len(funcs) else (f.insns[-1].off + 16 if f.insns else f.start)
                if f.insns and f.insns[-1].end == f.insns[-1].off:
                    f.insns[-1].end = f.end
        self._resolve_section_relocs()
        # module_init()/module_exit() make init_module/cleanup_module aliases: use the real name.
        for f in list(self.functions.values()):
            if f.name in ("init_module", "cleanup_module"):
                for sname, sec, value, size in self.symbols:
                    if sec == f.section and value == f.start and sname not in (f.name,) \
                            and not sname.startswith(("__", ".")):
                        f.name = sname
                        self.functions[sname] = f
                        break

    def _resolve_section_relocs(self):
        """Relocations against a section (static variables, string literals) name the section
        and an addend; turn them into the symbol they point into, with the real offset."""
        by_sec: Dict[str, List[Tuple[int, int, str]]] = {}
        for name, sec, value, size in self.symbols:
            if name and not name.startswith((".", "__UNIQUE_ID", "__func__")):
                by_sec.setdefault(sec, []).append((value, size, name))
        for f in self.functions.values():
            for insn in f.insns:
                fixed = []
                for p, typ, text in insn.relocs:
                    m = re.match(r"^(\.[\w.]+)(?:([+-])0x([0-9a-f]+))?$", text)
                    if not m:
                        fixed.append((p, typ, text))
                        continue
                    sec = m.group(1)
                    add = int(m.group(3), 16) * (-1 if m.group(2) == "-" else 1) if m.group(3) else 0
                    off = add + (insn.end - p if typ in ("R_X86_64_PC32", "R_X86_64_PLT32") else 0)
                    name = None
                    for value, size, sname in by_sec.get(sec, []):
                        if value <= off < value + max(size, 1):
                            name = sname
                            off -= value
                            break
                    if name:
                        fixed.append((p, typ, name + ("+0x%x" % off if off else "")))
                    else:
                        fixed.append((p, typ, "%s+0x%x" % (sec, off)))
                insn.relocs = fixed

    def function_at(self, section, off):
        for f in self.by_section.get(section, []):
            if f.start <= off < f.end:
                return f
        return None

    def all_insns(self):
        for f in self.functions.values():
            for i in f.insns:
                yield f, i

    def string_at(self, section, off, limit=120):
        data = self.sections.get(section, b"")
        end = data.find(b"\0", off, off + limit)
        if off >= len(data):
            return None
        raw = data[off:end if end >= 0 else off + limit]
        return raw.decode("latin-1") if raw and _printable(raw) else None

    def find_text(self, needle: bytes):
        """Where in this file's read-only data a byte string occurs: (section, offset, symbol)."""
        out = []
        for name, data in self.sections.items():
            if not name.startswith(".rodata") and name not in (".data",):
                continue
            pos = data.find(needle)
            while pos >= 0:
                sym = None
                for sname, ssec, value, size in self.symbols:
                    if ssec == name and value <= pos < value + max(size, 1) and not sname.startswith("."):
                        sym = sname
                        break
                start = data.rfind(b"\0", 0, pos) + 1
                out.append((name, start, sym))
                pos = data.find(needle, pos + 1)
        return out


# ---------------------------------------------------------------------------- the triage

class Report:
    def __init__(self):
        self.causes: List[str] = []
        self.notes: List[str] = []

    def cause(self, text):
        if text not in self.causes:
            self.causes.append(text)


class Triage:
    def __init__(self, prog: drgn.Program, ours: List[KoFile], folder: str, others=None):
        self.prog = prog
        self.others = {k.name: k for k in (others or [])}
        self.ours = ours
        self.ours_by_name = {k.name: k for k in ours}
        self.folder = folder
        self.report = Report()
        self.dmesg = ""
        self.flagged: Dict[int, str] = {}
        self.focus: List[Tuple[object, str]] = []  # tasks worth a look: (task, why)

    # ----- small helpers

    def sym(self, addr):
        try:
            s = self.prog.symbol(addr)
            return s
        except LookupError:
            return None

    def module_symbol(self, addr):
        """Name of a function in a loaded module that has no debug info, from the symbol table
        of its .ko file next to the dump (drgn does not know those symbols)."""
        mod = self.module_of(addr)
        ko = self.others.get(mod) if mod else None
        if ko is None:
            return None
        try:
            from drgn.helpers.linux.module import find_module
            m = find_module(self.prog, mod)
            base = m.mem[0].base.value_()  # MOD_TEXT
        except Exception:
            return None
        for name, sec, value, size in ko.symbols:
            if sec == ".text" and base + value <= addr < base + value + max(size, 1) and not name.startswith("."):
                return name, addr - base - value
        return None

    def name_of(self, addr):
        s = self.sym(addr)
        if s is None:
            return _hex(addr)
        off = addr - s.address
        return s.name + ("+0x%x" % off if off else "")

    def module_of(self, addr):
        try:
            m = self.prog.module(addr)
            return m.name
        except (LookupError, AttributeError):
            return None

    def line(self, addr):
        try:
            loc = list(self.prog.source_location(addr))
        except (LookupError, AttributeError, ValueError, TypeError):
            return None
        best = None
        for frame in loc:
            path = frame.filename or ""
            if best is None:
                best = frame
            if not path.endswith(".h") and "/include/" not in path:
                best = frame
                break
        return "%s:%d" % (os.path.basename(best.filename or "?"), best.line) if best else None

    def read(self, addr, size):
        try:
            return self.prog.read(addr, size)
        except FaultError:
            return None

    def u64(self, addr):
        try:
            return self.prog.read_u64(addr)
        except FaultError:
            return None

    def mapped(self, addr):
        return self.read(addr, 1) is not None

    def func_of(self, addr):
        """(KoFile, Function, offset in function) for an address in one of our modules."""
        s = self.sym(addr)
        mod = self.module_of(addr)
        if s is None or mod not in self.ours_by_name:
            return None
        ko = self.ours_by_name[mod]
        f = ko.functions.get(s.name)
        if f is None:
            return None
        return ko, f, f.start + (addr - s.address)

    def func_addr(self, name):
        try:
            return self.prog.symbol(name).address
        except LookupError:
            return None

    def where(self, ko, f, insn=None):
        addr = self.func_addr(f.name)
        line = None
        if addr is not None:
            line = self.line(addr + ((insn.off if insn else f.start) - f.start))
        return "`%s` (%s)" % (f.name, line) if line else "`%s`" % f.name

    def is_ours_frame(self, frame):
        try:
            return self.module_of(frame.pc) in self.ours_by_name
        except Exception:
            return False

    # ----- register tracing in our code

    def arg_source(self, f: Function, idx: int, reg: str, depth=0):
        """Where the value of ``reg`` at instruction ``idx`` comes from, walking back through
        moves and lea. Returns (kind, symbol, offset) with kind 'global' (the value of a
        global), 'addr' (the address of a global), 'field' (a field of what a global points
        to), or None."""
        if depth > 4:
            return None
        reg64 = _reg64(reg)
        for back in range(idx - 1, max(-1, idx - 24), -1):
            insn = f.insns[back]
            if insn.is_call():
                return None
            dest = insn.dest()
            if _reg64(dest) != reg64 or insn.mnem not in ("mov", "lea", "movzx", "movsx", "movsxd"):
                continue
            src = insn.src()
            if insn.sym:
                if insn.mnem == "lea" or not src.startswith(("QWORD PTR", "DWORD PTR", "BYTE PTR", "WORD PTR")):
                    return ("addr", insn.sym, insn.addend if "rip" not in src else 0)
                return ("global", insn.sym, max(insn.addend, 0))
            m = re.match(r"(?:\w+ PTR )?\[(\w+)(?:\+0x([0-9a-f]+))?\]$", src)
            if m:
                inner = self.arg_source(f, back, m.group(1), depth + 1)
                off = int(m.group(2), 16) if m.group(2) else 0
                if inner and inner[0] == "global":
                    kind = "field" if insn.mnem != "lea" else "fieldaddr"
                    return (kind, inner[1], off)
                if inner and inner[0] == "addr":
                    return ("global", inner[1], off)
                return inner
            if re.match(r"^\w+$", src):
                return self.arg_source(f, back, src, depth + 1)
            return None
        return None

    def calls_to(self, name):
        out = []
        for ko in self.ours:
            for f, i in ko.all_insns():
                if i.callee() == name:
                    out.append((ko, f, i))
        return out

    def refs_to(self, sym):
        out = []
        for ko in self.ours:
            for f, i in ko.all_insns():
                if any(re.split(r"[+-]0x", r[2])[0] == sym for r in i.relocs):
                    out.append((ko, f, i))
        return out

    def stores_to(self, sym, zero=None):
        """Instructions that store to a global (zero=True: store 0; False: store non-zero)."""
        out = []
        for ko, f, i in self.refs_to(sym):
            if i.mnem not in ("mov", "and", "or", "xor", "add", "sub", "inc", "dec"):
                continue
            if "rip" not in i.dest() and "PTR" not in i.dest():
                continue
            if not re.search(r"PTR \[rip", i.dest()) and "[rip" not in i.dest():
                continue
            is_zero = i.mnem == "mov" and i.src() in ("0x0", "0")
            if zero is None or zero == is_zero:
                out.append((ko, f, i))
        # A register that was zeroed (xor eax,eax) and then stored.
        if zero is not False:
            for ko, f, i in self.refs_to(sym):
                if i.mnem == "mov" and "[rip" in i.dest():
                    idx = f.insns.index(i)
                    r = _reg64(i.src())
                    for back in range(idx - 1, max(-1, idx - 8), -1):
                        b = f.insns[back]
                        if b.mnem == "xor" and _reg64(b.dest()) == r and _reg64(b.src()) == r:
                            out.append((ko, f, i))
                            break
                        if _reg64(b.dest()) == r:
                            break
        return out

    def callers_text(self, name, limit=3):
        hits = self.calls_to(name)
        if not hits:
            return ""
        return " (called by %s)" % ", ".join(sorted({self.where(k, f, i) for k, f, i in hits[:limit]}))

    def paths_without(self, f: Function, start_idx: int, stop):
        """Exits of ``f`` reachable from ``start_idx`` without passing an instruction for which
        ``stop`` is true: [(exit insn, the conditional branch taken on the way)]."""
        by_off = {x.off: k for k, x in enumerate(f.insns)}
        seen = set()
        work = [(start_idx, None)]
        exits = []
        while work:
            k, branch = work.pop()
            while k is not None and k < len(f.insns) and k not in seen:
                seen.add(k)
                x = f.insns[k]
                if stop(x):
                    break
                if x.mnem.startswith("ret") or (x.mnem == "jmp" and x.callee() and x.callee() != "__x86_return_thunk"
                                                 and x.target is None):
                    exits.append((x, branch))
                    break
                if x.mnem == "jmp" and x.sym == "__x86_return_thunk":
                    exits.append((x, branch))
                    break
                if x.mnem == "jmp":
                    if x.target is not None and x.target in by_off:
                        k = by_off[x.target]
                        continue
                    break
                if x.mnem.startswith("j") and x.target is not None:
                    if x.target in by_off:
                        work.append((by_off[x.target], x))
                    k += 1
                    branch = branch or x
                    continue
                if x.callee() in ("__stack_chk_fail", "BUG", "panic"):
                    break
                k += 1
        return exits

    # ----- dump-wide facts

    def collect(self):
        try:
            self.dmesg = get_dmesg(self.prog).decode("utf-8", "replace")
        except Exception:
            self.dmesg = ""
        self.oops = self.last_oops()
        try:
            self.release = self.prog["init_uts_ns"].name.release.string_().decode()
        except Exception:
            self.release = "?"
        try:
            self.crashed = self.prog.crashed_thread()
        except Exception:
            self.crashed = None
        self.tasks = list(for_each_task(self.prog))

    def last_oops(self):
        lines = self.dmesg.splitlines()
        start = None
        for k, line in enumerate(lines):
            if re.search(r"BUG: |kernel BUG at |WARNING: CPU: |WARNING: \S+:\d+ at |general protection fault|Oops|"
                         r"INFO: task .* blocked for more than|"
                         r"soft lockup|hard LOCKUP|Kernel panic - not syncing", line):
                if start is None or "Kernel panic" not in line:
                    start = k if start is None or "Kernel panic" in lines[start] or k > start + 60 else start
        if start is None:
            return ""
        return "\n".join(lines[start:start + 80])

    def panic_line(self):
        for line in reversed(self.dmesg.splitlines()):
            if "Kernel panic - not syncing" in line:
                return line.split("]", 1)[-1].strip()
        return None

    def last_unloaded(self):
        m = re.findall(r"\[last unloaded: ([\w-]+)\]", self.dmesg)
        return m[-1].replace("-", "_") if m else None

    # ----- run

    def run(self):
        self.collect()
        text = self.oops
        if "BUG: KASAN: " in self.dmesg and self.kasan():
            return self.render()
        if re.search(r"stack guard page was hit|kernel stack overflow", self.dmesg):
            self.stack_overflow()
            return self.render()
        if re.search(r"refcount_t: (underflow|saturated|addition on 0|decrement hit 0)", self.dmesg) or \
                "panic_on_warn" in (self.panic_line() or ""):
            self.warning()
            if self.report.causes:
                return self.render()
        if re.search(r"soft lockup|hard LOCKUP", text) or re.search(r"softlockup|hardlockup", self.panic_line() or ""):
            self.spin_hang()
        elif re.search(r"blocked for more than", text) or "hung_task" in (self.panic_line() or ""):
            self.mutex_hang()
        else:
            if re.search(r"kernel BUG at |WARNING: CPU: \d+ PID: \d+ at |WARNING: \S+:\d+ at ", self.oops):
                self.assertion()
            if not self.report.causes:
                self.fault()
            if not self.report.causes:
                self.spin_hang(quiet=True)
                self.mutex_hang(quiet=True)
        return self.render()

    # ----- faults

    def fault_frames(self):
        """The crashed thread's stack from the faulting instruction down (the exception and
        panic frames above it are dropped)."""
        if self.crashed is None:
            return []
        try:
            frames = list(self.crashed.stack_trace())
        except Exception:
            return []
        for k, f in enumerate(frames):
            name = f.name or ""
            if name.startswith(("asm_exc_", "asm_sysvec_", "asm_common_interrupt")) and k + 1 < len(frames):
                return frames[k + 1:]
        return frames

    def fault(self):
        frames = self.fault_frames()
        if not frames:
            return
        head = re.search(r"(BUG: kernel NULL pointer dereference, address: (\w+)|"
                         r"BUG: unable to handle page fault for address: (\w+)|"
                         r"general protection fault, probably for non-canonical address (0x\w+)|"
                         r"general protection fault|BUG: kernel paging request at (\w+))", self.oops)
        addr = None
        if head:
            for g in head.groups()[1:]:
                if g:
                    addr = int(g, 16)
                    break
        shadow = re.search(r"KASAN: (null-ptr-deref|wild-memory-access|user-memory-access) in range \[(0x\w+)-", self.dmesg)
        if shadow:  # KASAN's check faulted on the shadow; this is the address the code used
            addr = int(shadow.group(2), 16)
        f0 = frames[0]
        try:
            regs = f0.registers()
        except Exception:
            regs = {}
        pc = f0.pc
        self.fault_pc = pc
        if self.sym(pc) is None and self.module_of(pc) is None:
            self.jump_into_nowhere(pc, regs, frames)
            return
        if addr is not None and addr < 0x10000:
            self.null_pointer(frames, addr)
            return
        if addr is not None and (addr >> 47) not in (0, 0x1FFFF):
            self.text_pointer(frames, addr)
            return
        if addr is not None:
            self.bad_pointer(frames, addr)

    # ----- KASAN reports (use-after-free, out-of-bounds, double free)

    KASAN_SKIP = re.compile(
        r"^(dump_stack|dump_stack_lvl|print_report|print_address_description|kasan_|__kasan_|____kasan_|"
        r"__asan_|kasan_report|check_region_inline|kasan_check_range|__kasan_check|kmem_cache_|kmalloc|"
        r"__kmalloc|__do_kmalloc|kmalloc_trace|kfree|slab_free|__slab_free|do_slab_free|kvfree|kvmalloc|"
        r"kzalloc|kmemdup|kstrdup|krealloc|__kmem_cache|kfree_sensitive|slab_post_alloc|"
        r"__memcpy|memcpy|memmove|memset|__memset|__memmove|kasan_save|stack_trace_save|"
        r"rcu_core|rcu_do_batch|__rcu_|kfree_rcu|rcu_cblist|__do_softirq|handle_softirqs|"
        r"__irq_exit|irq_exit|sysvec_|asm_sysvec|run_ksoftirqd|smpboot_thread_fn|kthread|ret_from_fork|"
        r"entry_SYSCALL|do_syscall_64|x64_sys_call|__x64_sys_|__do_sys_|__se_sys_|__ia32_sys)")

    def kasan_block(self):
        lines = self.dmesg.splitlines()
        start = next((k for k, l in enumerate(lines) if "BUG: KASAN: " in l), None)
        if start is None:
            return None
        end = next((k for k in range(start + 1, min(len(lines), start + 400))
                    if lines[k].rstrip().endswith("==========") or "Kernel panic" in lines[k]), len(lines))
        return [l.split("] ", 1)[-1] if l.startswith("[") else l for l in lines[start:end]]

    def kasan_frames(self, block, header):
        """Function names (with file:line) of one stack in the report: the call trace when
        header is None, else the stack under 'Allocated by task', 'Freed by task' and so on."""
        out, inside, k = [], header is None, 0
        for l in block:
            t = l.strip()
            if header is not None and t.startswith(header):
                inside = True
                continue
            if not inside:
                continue
            if header is None and t.startswith(("Allocated by", "Freed by", "The buggy address", "Last potentially")):
                break
            if header is not None and (not t or t.startswith(("Allocated by", "Freed by", "The buggy",
                                                              "Last potentially", "Second to last"))):
                if out:
                    break
                continue
            m = re.match(r"^(\?\s+)?([\w.]+)\+0x([0-9a-f]+)/0x[0-9a-f]+(?:\s+\[(\w+)\])?", t)
            if not m or m.group(1):
                continue
            name, off, mod = m.group(2), int(m.group(3), 16), m.group(4)
            if self.KASAN_SKIP.match(name):
                continue
            addr = self.func_addr(name)
            line = self.line(addr + off - 1) if addr is not None and off else None
            out.append((name, mod, line))
        return out

    def kasan(self):
        block = self.kasan_block()
        if not block:
            return False
        head = re.search(r"BUG: KASAN: ([\w-]+) in ([\w.]+)", block[0])
        kind, func = (head.group(1), head.group(2)) if head else ("?", "?")
        acc = next((re.search(r"(Read|Write) of size (\d+) at addr (\w+) by task (\S+)", l)
                    for l in block if re.search(r"(Read|Write) of size", l)), None)
        if kind in ("null-ptr-deref", "wild-memory-access", "user-memory-access"):
            return False  # a plain bad pointer: the fault analysis handles it
        fmt = lambda fr: ", ".join("`%s`%s%s" % (n, " [%s]" % m if m else "", " (%s)" % ln if ln else "")
                                   for n, m, ln in fr[:4])
        access = self.kasan_frames(block, None)
        alloc = self.kasan_frames(block, "Allocated by task")
        freed = self.kasan_frames(block, "Freed by task")
        aux = self.kasan_frames(block, "Last potentially related work creation") or \
            self.kasan_frames(block, "Second to last potentially related work creation")
        joined = " ".join(l.strip() for l in block)
        om = re.search(r"belongs to the object at (\w+) which belongs to the cache (\S+) of size (\d+)", joined)
        lm = re.search(r"is located (\d+) bytes (inside of|to the right of|to the left of) (freed |allocated )?(\d+)-byte region", joined)
        obj = ("The address is in a %s-byte object of slab cache `%s` at %s" % (om.group(3), om.group(2), om.group(1))
               if om else "")
        where = ("%s bytes %s the %s%s-byte region" % (lm.group(1), lm.group(2), lm.group(3) or "", lm.group(4))
                 if lm else "")
        who = re.search(r"by task (\S+)", acc.group(0)).group(1) if acc else "?"
        alloc_task = next((re.search(r"Allocated by task (\d+)", l) for l in block if "Allocated by task" in l), None)
        free_task = next((re.search(r"Freed by task (\d+)", l) for l in block if "Freed by task" in l), None)
        verb = {"slab-use-after-free": "used after it was freed", "use-after-free": "used after it was freed",
                "vmalloc-use-after-free": "used after it was freed",
                "double-free": "freed twice", "invalid-free": "freed with a pointer that is not "
                "the start of a live object"}.get(kind, None)
        text = "**Memory error caught by KASAN (%s):** " % kind
        if acc:
            text += "%s of %s bytes at %s in `%s`" % (acc.group(1), acc.group(2), acc.group(3), func)
        else:
            text += "in `%s`" % func
        if access:
            text += ", on the path %s" % fmt(access)
        text += "."
        if obj or where:
            text += " %s%s." % (obj, (", " if obj else " ") + where if where else "")
        if verb:
            text += " The object was %s." % verb
        if freed:
            text += " Freed by%s: %s." % (" task %s" % free_task.group(1) if free_task else "", fmt(freed))
        if alloc:
            text += " Allocated by%s: %s." % (" task %s" % alloc_task.group(1) if alloc_task else "", fmt(alloc))
        if aux:
            text += " Last related work/RCU queued at: %s." % fmt(aux)
        if verb and freed:
            same = free_task and re.search(r"/(\d+)", acc.group(0) if acc else "") and \
                free_task.group(1) == re.search(r"/(\d+)", acc.group(0)).group(1)
            text += (" The free happened in the same task as the later use, so one code path frees "
                     "the object and then keeps using it (or a callee frees what its caller still "
                     "holds)." if same else
                     " The free and the use ran in different tasks: a lifetime race. Something still "
                     "referenced the object when it was freed (a timer, work item, RCU reader, socket "
                     "or file still in use).")
            text += (" Fix the lifetime at the free site or at the owner that should hold a "
                     "reference (stop, cancel or flush the users before freeing; take a reference; "
                     "clear the pointer under the lock), not by adding a check at the use.")
        elif "out-of-bounds" in kind:
            if lm and lm.group(2) != "inside of":
                text += " The access is %s bytes %s a %s-byte object, so a length or index was not " \
                    "checked against the object's size." % (lm.group(1), lm.group(2), lm.group(4))
            text += (" Find where that length or index comes from (often a size field read from user "
                     "space, a packet or a disk image) and check it before the access; also check the "
                     "allocation size%s." % (" at %s" % fmt(alloc[:1]) if alloc else ""))
        self.report.cause(text)
        self.focus_task(self.crashed.object if self.crashed else None, "crashed here")
        return True

    # ----- assertions (BUG_ON / WARN_ON)

    def assertion(self):
        bug = re.search(r"kernel BUG at ([^\s:]+):(\d+)!", self.oops)
        # 6.x: "WARNING: CPU: 3 PID: 1 at fs/x.c:10 func+0x1/0x2"; 7.x: "WARNING: fs/x.c:10 at func+0x1/0x2, CPU#3: ..."
        warn = re.search(r"WARNING: CPU: \d+ PID: \d+ at ([^\s:]+):(\d+) (\S+)", self.oops) or \
            re.search(r"WARNING: ([^\s:]+):(\d+) at ([^\s,]+)", self.oops)
        m = bug or warn
        kind = "BUG_ON/BUG()" if bug else "WARN_ON/WARN()"
        frames = self.fault_frames()
        if not frames:
            return
        f0 = frames[0]
        name0 = _fname(f0) or "?"
        if name0 in ("__queue_work", "queue_work_on", "queue_delayed_work_on", "__queue_delayed_work",
                     "mod_delayed_work_on") or (m and m.group(1).endswith("kernel/workqueue.c")):
            if self.workqueue_drain(frames):
                return
        k, fr = self.first_ours(frames)
        site = "%s:%s" % (m.group(1), m.group(2)) if m else self.line(f0.pc)
        text = "**Assertion failed (%s):** the check in `%s` at %s fired" % (kind, name0, site)
        if k:
            text += ", reached from your %s" % self.frame_where(fr)
        text += (" and panicked the machine (panic_on_warn)." if warn and "panic_on_warn" in self.dmesg
                 else ".")
        shown, disk = [], []
        for n_, frame in enumerate(frames[: (k or 0) + 3][:5]):
            vals, dvals = self.frame_values(frame, deep=(n_ == 0))
            if vals:
                shown.append("in `%s`: %s" % (_fname(frame) or "?", ", ".join(vals)))
            disk += dvals
        if shown:
            text += " Values at the check: " + "; ".join(shown) + "."
        if name0 in ("drop_nlink", "inc_nlink", "clear_nlink", "set_nlink"):
            text += self.nlink_hint(frames)
        if disk and not self.is_filesystem(fr if k is not None else f0):
            disk = []
        if disk:
            seen = []
            for d in disk:
                if d not in seen:
                    seen.append(d)
            text += (" Some of these are on-disk fields (little/big-endian types), so they came from "
                     "the storage image as written: %s. A corrupt or crafted image reaches this "
                     "check with values the code never validated. Validate these fields where the "
                     "structure is first read from disk and fail with a corruption error there; do "
                     "not just remove the assertion." % ", ".join(seen[:8]))
            checks = self.validators(fr if k is not None else f0)
            if checks:
                text += " Existing validators in that module: %s." % ", ".join(checks)
        self.report.cause(text)
        self.focus_task(self.crashed.object if self.crashed else None, "crashed here")

    def int_members(self, obj, prefix, t, limit=5):
        out = []
        for mem in getattr(t, "members", []):
            if not mem.name or mem.name.startswith("_"):
                continue
            try:
                if mem.type.unaliased().kind in (drgn.TypeKind.INT, drgn.TypeKind.ENUM):
                    out.append("%s%s=%s" % (prefix, mem.name, obj.member_(mem.name).value_()))
            except Exception:
                continue
            if len(out) >= limit:
                break
        return out

    def frame_values(self, frame, limit=10, deep=False):
        """Scalar parameters and locals of a frame, and on-disk (__le/__be) fields of the
        structures its pointers point to."""
        vals, disk = [], []
        try:
            names = frame.locals()
        except Exception:
            return vals, disk
        for n in names:
            if n.startswith("__"):
                continue
            try:
                o = frame[n]
            except Exception:
                continue
            if getattr(o, "absent_", True):
                continue
            try:
                t = o.type_.unaliased()
                if t.kind in (drgn.TypeKind.INT, drgn.TypeKind.BOOL, drgn.TypeKind.ENUM):
                    if len(vals) < limit:
                        vals.append("%s=%s" % (n, o.value_()))
                elif t.kind == drgn.TypeKind.POINTER:
                    v = o.value_()
                    target = t.type.unaliased()
                    if v == 0:
                        if len(vals) < limit:
                            vals.append("%s=NULL" % n)
                        continue
                    if target.kind in (drgn.TypeKind.STRUCT, drgn.TypeKind.UNION):
                        found = self.disk_fields(o[0], n + "->", target)
                        disk += found
                        if deep and not found and drgn.sizeof(target) <= 128:
                            vals += self.int_members(o[0], n + "->", target)
            except Exception:
                continue
        return vals, disk

    def disk_fields(self, obj, prefix, t, depth=0):
        out = []
        if depth > 1:
            return out
        try:
            members = t.members
        except Exception:
            return out
        for mem in members:
            if not mem.name:
                continue
            mt = mem.type
            tn = mt.type_name() if hasattr(mt, "type_name") else ""
            try:
                if re.match(r"__(le|be)(16|32|64)$", tn):
                    v = obj.member_(mem.name).value_()
                    out.append("`%s%s`=%d" % (prefix, mem.name, _swap(v, tn)))
                elif mt.unaliased().kind == drgn.TypeKind.STRUCT and depth == 0 and len(out) < 6:
                    out += self.disk_fields(obj.member_(mem.name), prefix + mem.name + ".",
                                            mt.unaliased(), depth + 1)
            except Exception:
                continue
            if len(out) >= 6:
                break
        return out

    def is_filesystem(self, frame):
        mod = self.module_of(frame.pc)
        ko = self.ours_by_name.get(mod) if mod else None
        return bool(ko and any(n.endswith("fill_super") or "fill_super" in n for n in ko.functions))

    def validators(self, frame):
        """Functions of the frame's module whose names say they check on-disk data."""
        mod = self.module_of(frame.pc)
        ko = self.ours_by_name.get(mod) if mod else None
        if ko is None:
            return []
        names = sorted(n for n in ko.functions
                       if re.search(r"(?<!in)validate|sanity|_check_|verify|corrupt", n)
                       and not n.startswith(("__SCT__", "__tp", "__traceiter", "__probestub",
                                             "trace_event", "perf_trace", "trace_raw")))
        return ["`%s`" % n for n in names[:8]]

    def nlink_hint(self, frames):
        for frame in frames[:3]:
            try:
                inode = frame["inode"]
                if inode.absent_:
                    continue
                nlink = inode.member_("i_nlink").value_()
                mode = inode.i_mode.value_()
                kind = "a directory" if (mode & 0o170000) == 0o040000 else "a file"
                return (" The inode is %d, %s, with i_nlink=%d: its link count was already %s when "
                        "the code changed it, so it was wrong before this call (a directory needs at "
                        "least 2). If it was read from disk that way, the on-disk link count was "
                        "never checked when the inode was loaded." % (
                            inode.i_ino.value_(), kind, nlink, "0" if nlink == 0 else "at its limit"))
            except Exception:
                continue
        return ""

    def workqueue_drain(self, frames):
        """__queue_work warns when work is queued on a workqueue being drained or destroyed.
        Find the task that drains it."""
        k, fr = self.first_ours(frames)
        drainer = None
        for t in self.tasks:
            try:
                st = list(self.prog.stack_trace(t))
            except Exception:
                continue
            names = [f.name or "" for f in st]
            if any(n in ("drain_workqueue", "destroy_workqueue") for n in names):
                drainer = (t, st)
                break
        queuer = self.frame_where(fr) if k is not None else "`%s`" % (_fname(frames[0]) or "?")
        wqtext = ""
        for frame in frames[:3]:
            try:
                wq = frame["wq"]
                if wq.absent_:
                    continue
                flags = wq.flags.value_()
                state = [n for bit, n in ((1 << 16, "draining"), (1 << 15, "being destroyed")) if flags & bit]
                wqtext = " The workqueue is `%s`%s." % (wq.name.string_().decode(),
                                                       (" (marked %s)" % " and ".join(state)) if state else "")
                break
            except Exception:
                continue
        if drainer is None:
            for t in self.tasks:
                try:
                    st = list(self.prog.stack_trace(t))
                except Exception:
                    continue
                if self.crashed is not None and t.value_() == self.crashed.object.value_():
                    continue
                hit = next((f for f in st if self.is_ours_frame(f) and re.search(
                    r"close|unregister|destroy|shutdown|teardown|remove|release|exit", f.name or "")), None)
                if hit:
                    drainer = (t, st)
                    break
            if drainer is not None:
                t, st = drainer
                text = ("**Work queued on a workqueue during teardown:** %s queued work while %s is "
                        "tearing the device down in %s.%s Queuing onto a workqueue that is draining "
                        "or being destroyed is what this warning catches: a timer of a delayed work "
                        "or another thread queued it after teardown began. Fix the teardown side: "
                        "disable or cancel every work item that can still be queued "
                        "(disable_delayed_work_sync / cancel_delayed_work_sync) before "
                        "drain_workqueue/destroy_workqueue, under the lock the queuers take." % (
                            queuer, self.task_label(t),
                            self.frame_where(next(f for f in st if self.is_ours_frame(f) and re.search(
                                r"close|unregister|destroy|shutdown|teardown|remove|release|exit",
                                f.name or ""))), wqtext))
                self.report.cause(text)
                self.focus_task(self.crashed.object if self.crashed else None, "queued the work")
                self.focus_task(t, "tears the device down")
                return True
            text = ("**Work queued on a workqueue that is being drained or destroyed:** %s queued "
                    "work after the workqueue's owner started tearing it down (no task is still "
                    "inside drain_workqueue/destroy_workqueue in this dump, so the drain already "
                    "finished or ran elsewhere).%s Stop queuing once teardown starts: cancel or "
                    "disable the work items (disable_delayed_work_sync / cancel_*_sync) before "
                    "draining, under the same lock that queuers check." % (queuer, wqtext))
            self.report.cause(text)
            self.focus_task(self.crashed.object if self.crashed else None, "crashed here")
            return True
        t, st = drainer
        ours = next((f for f in st if self.is_ours_frame(f)), None)
        text = ("**Work queued on a workqueue that is being drained:** %s queued work while %s "
                "drains the same workqueue%s. During drain_workqueue() only work already on the "
                "queue may queue more; anything else (a timer of a delayed work, another thread) "
                "trips this warning. Fix the teardown side: before draining, disable or cancel "
                "every work item that can still be queued (disable_delayed_work_sync / "
                "cancel_delayed_work_sync), under the lock the queuers take, so nothing can be "
                "queued during the drain." % (
                    queuer, self.task_label(t),
                    ((" in %s" % self.frame_where(ours)) if ours else "") + "." + wqtext.rstrip(".")))
        self.report.cause(text)
        self.focus_task(self.crashed.object if self.crashed else None, "queued the work")
        self.focus_task(t, "drains the workqueue")
        return True

    def first_ours(self, frames):
        for k, f in enumerate(frames):
            if self.is_ours_frame(f):
                return k, f
        return None, None

    def call_before(self, ret_addr):
        """Our call instruction that returns to ``ret_addr``: (ko, function, index)."""
        hit = self.func_of(ret_addr - 1)
        if not hit:
            return None
        ko, f, off = hit
        ret_off = off + 1
        for k, x in enumerate(f.insns):
            if x.end == ret_off and (x.is_call() or x.mnem == "jmp"):
                return ko, f, k
        return None

    def jump_into_nowhere(self, pc, regs, frames):
        sp = regs.get("rsp")
        ret = self.u64(sp) if sp else None
        site = self.call_before(ret) if ret else None
        if site is None:
            self.report.cause("**Jump to an address that is not code:** the CPU was at %s, which is "
                              "in no module and not in the kernel." % _hex(pc))
            return
        ko, f, k = site
        call = f.insns[k]
        caller = self.where(ko, f, call)
        callee = call.callee()
        if callee and not callee.startswith("__x86_indirect_thunk"):
            self.flipped_call(ko, f, call, pc, ret, callee)
            return
        # An indirect call: the pointer came from somewhere in our data.
        hits = self.find_value_in_our_data(pc)
        where = ", ".join(hits[:3]) if hits else None
        gone = self.last_unloaded()
        text = ("**Call into code that is gone:** %s called %s through a function pointer, and "
                "nothing is loaded there." % (caller, _hex(pc)))
        if where:
            text += " The pointer is stored in %s." % where
        if gone:
            text += " The kernel log names `%s` as the last module unloaded." % gone
        owner = self.registering_module(hits, gone)
        if owner:
            text += " " + owner
        else:
            text += " The entry was left in place when the code it points to went away: remove it before unloading."
        self.report.cause(text)

    def find_value_in_our_data(self, value):
        out = []
        for ko in self.ours:
            for sname, ssec, svalue, size in ko.symbols:
                if ssec not in (".data", ".bss") or size < 8 or sname.startswith("."):
                    continue
                try:
                    obj = self.prog.object(sname)
                except (LookupError, KeyError):
                    continue
                if not obj.address_:
                    continue
                data = self.read(obj.address_, size)
                if not data:
                    continue
                for off in range(0, size - 7, 8):
                    if struct.unpack_from("<Q", data, off)[0] == value:
                        out.append("`%s`" % _member_path(obj, off))
        return out

    def registering_module(self, hits, gone):
        """For a table entry in fabnet that points into an unloaded module: the exported
        register / unregister functions of the table, and which of our modules calls the
        first without the second in its exit path."""
        if not hits:
            return None
        table = hits[0].strip("`").split("[")[0].split(".")[0]
        writers = set()
        for ko, f, i in self.refs_to(table):
            if f.name in ("init_module", "cleanup_module"):
                continue
            if i.mnem == "mov" and "PTR [" in i.dest():
                writers.add(f.name)
            elif i.mnem == "lea" and any(x.callee() in ("memset", "memcpy") for x in f.insns):
                writers.add(f.name)
        if not writers:
            return None
        regs, unregs = [], []
        for name in sorted(writers):
            f = None
            for ko in self.ours:
                f = ko.functions.get(name) or f
            if f is None:
                continue
            calls = {i.callee() for i in f.insns}
            stores_zero = "memset" in calls or any(
                i.mnem == "mov" and "PTR [" in i.dest() and i.src() in ("0x0", "0") and i.sym and
                i.sym.split("+")[0] == table for i in f.insns)
            (unregs if stores_zero or "unregister" in name else regs).append(name)
        parts = []
        if regs:
            parts.append("`%s` is filled by %s" % (table, ", ".join("`%s`" % r for r in regs)))
        if unregs:
            parts.append("emptied by %s" % ", ".join("`%s`" % u for u in unregs))
        culprit = None
        for ko in self.ours:
            calls_reg = [(f, i) for f, i in ko.all_insns() if i.callee() in regs]
            if not calls_reg:
                continue
            exit_fns = list({id(f): f for f in ko.functions.values()
                             if f.section == ".exit.text" or f.name == "cleanup_module"}.values())
            calls_unreg = any(i.callee() in unregs for f in exit_fns for i in f.insns)
            if not calls_unreg and (gone is None or ko.name == gone):
                f, i = calls_reg[0]
                culprit = ("`%s` registers an entry in %s and its exit (%s) never calls %s, so the "
                           "entry outlives the module. Unregister it in the module's exit function." % (
                               ko.name, self.where(ko, f, i),
                               ", ".join("`%s`" % e.name for e in exit_fns) or "no exit function",
                               " / ".join("`%s`" % u for u in unregs) or "an unregister function"))
        text = "; ".join(parts) + "." if parts else ""
        return (text + " " + culprit) if culprit else (text or None)

    def flipped_call(self, ko, f, call, pc, ret, callee):
        intended = self.func_addr(callee)
        mem = self.read(ret - 5, 5) or b""
        text = ("**Jump into nowhere from a direct call:** %s calls `%s`, but the CPU went to %s." % (
            self.where(ko, f, call), callee, _hex(pc)))
        if intended is not None:
            want = (intended - ret) & 0xFFFFFFFF
            got = (pc - ret) & 0xFFFFFFFF
            diff = want ^ got
            if diff and diff & (diff - 1) == 0:
                bit = diff.bit_length() - 1
                text += (" `%s` is at %s; the call's 32-bit offset in memory is %s instead of %s, "
                         "one bit (bit %d) different. The code in memory was changed after it was "
                         "loaded: a memory error, or something writing over the module's code." % (
                             callee, _hex(intended), _hex(got), _hex(want), bit))
            else:
                text += " `%s` is at %s; the call's offset in memory (%s) is not what was linked." % (
                    callee, _hex(intended), mem.hex())
        writer = self.code_writer(f)
        if writer:
            text = text.replace("**Jump into nowhere from a direct call:**",
                                "**Our code changed its own machine code:**") + " " + writer
        self.report.cause(text)

    def code_writer(self, target: Function):
        found = []
        for ko, f, i in self.refs_to(target.name):
            if f is target or i.is_call() or i.mnem == "jmp" or f.name.startswith("__pfx_"):
                continue
            writes = [x for x in f.insns if x.mnem in ("xor", "or", "and", "mov", "not", "add", "sub")
                      and re.search(r"BYTE PTR \[|WORD PTR \[", x.dest()) and "rip" not in x.dest()]
            calls = sorted({x.callee() for x in f.insns if x.callee() in
                            ("text_poke", "text_poke_bp", "memcpy", "memset", "set_memory_rw",
                             "copy_to_kernel_nofault")})
            if (writes or calls) and not any(f.name in x for x in found):
                how = ("calls %s" % ", ".join(calls)) if calls else "writes bytes through it"
                found.append("%s takes the address of `%s` as data (not to call it) and %s. That "
                             "is the writer to fix." % (self.where(ko, f, writes[0] if writes else i),
                                                       target.name, how))
        return " ".join(dict.fromkeys(found))

    def null_pointer(self, frames, addr):
        k, fr = self.first_ours(frames)
        if fr is None:
            self.report.cause("**NULL pointer dereference** at %s in `%s`, not in your modules." % (
                _hex(addr), frames[0].name))
            return
        hit = self.func_of(fr.pc if k == 0 else fr.pc - 1)
        if not hit:
            return
        ko, f, off = hit
        idx = f.index_of(off)
        src = None
        if idx is not None:
            x = f.insns[idx]
            if k > 0 and x.is_call():
                for reg in ("rdi", "rsi", "rdx"):
                    src = self.arg_source(f, idx, reg)
                    if src:
                        break
            else:
                m = re.search(r"\[(\w+)(?:\+0x[0-9a-f]+)?\]", x.ops)
                if m:
                    src = self.arg_source(f, idx, m.group(1))
        loaded = None
        if (src is None or src[0] not in ("global", "field", "fieldaddr")) and idx is not None:
            x = f.insns[idx]
            if k > 0 and x.is_call():
                for reg in ("rdi", "rsi", "rdx"):
                    loaded = self.field_load(f, idx, reg)
                    if loaded:
                        break
            else:
                m2 = re.search(r"\[(\w+)(?:\+0x[0-9a-f]+)?\]", x.ops)
                if m2:
                    loaded = self.field_load(f, idx, m2.group(1))
        inner = frames[0].name if k > 0 else None
        text = "**NULL pointer:** reading %s in %s%s." % (
            _hex(addr), self.where(ko, f, f.insns[idx] if idx is not None else None),
            (" (inside `%s`, called from there)" % inner) if inner else "")
        if src and src[0] in ("global", "field", "fieldaddr"):
            gname = src[1]
            try:
                now = self.prog.object(gname)
                val = now.value_() if now.type_.kind in (drgn.TypeKind.POINTER, drgn.TypeKind.INT) else None
            except (LookupError, KeyError, TypeError, ValueError):
                val = None
            text += " The pointer comes from `%s`%s." % (gname, ", which is NULL now" if val == 0 else "")
            clears = self.stores_to(gname, zero=True)
            sets = self.stores_to(gname, zero=False)
            if clears:
                text += " It is cleared by %s." % ", ".join(
                    sorted({self.where(c[0], c[1], c[2]) + self.callers_text(c[1].name) for c in clears}))
            if sets:
                text += " It is set by %s." % ", ".join(sorted({self.where(s[0], s[1], s[2]) for s in sets}))
            if clears:
                text += (" The clear ran while code that still uses it was queued or running: stop "
                         "or flush the users (cancel_work_sync, ...) before clearing it, and check "
                         "it before use.")
            if src[0] == "global":
                over = self.array_overrun(gname, src[2])
                if over:
                    text = ("**Array overrun wrote over a pointer:** %s The crash: reading %s in %s, "
                            "through `%s`, whose value %s was written by that overrun, not by an "
                            "assignment of the pointer." % (over, _hex(addr), self.where(
                                ko, f, f.insns[idx] if idx is not None else None),
                                _member_path(now, src[2]), _hex(addr)))
        extra = self.null_field_text(frames[k:k + 4], loaded[1]) if loaded else ""
        if not extra and not (src and src[0] in ("global", "field", "fieldaddr")):
            nulls = []
            for fr_ in frames[k:k + 4]:
                try:
                    for n in fr_.locals():
                        o = fr_[n]
                        if not o.absent_ and o.type_.unaliased().kind == drgn.TypeKind.POINTER \
                                and o.value_() == 0 and n not in nulls:
                            nulls.append(n)
                except Exception:
                    continue
            if nulls:
                extra = (" Pointer variables that are NULL at this point: %s. Find the path that "
                         "reaches here without setting it (for example a loop that never ran, or "
                         "an empty or corrupt structure)." % ", ".join("`%s`" % n for n in nulls[:6]))
        text += extra
        self.report.cause(text)
        self.focus_task(self.crashed.object if self.crashed else None, "crashed here")

    def field_load(self, f, idx, reg, depth=0):
        """The instruction before ``idx`` that loaded ``reg`` from memory as [base+off] (not a
        global): returns (base register, off)."""
        reg64 = _reg64(reg)
        for back in range(idx - 1, max(-1, idx - 24), -1):
            insn = f.insns[back]
            if insn.is_call():
                return None
            if _reg64(insn.dest()) != reg64:
                continue
            if insn.mnem not in ("mov", "movzx", "movsx", "movsxd"):
                return None
            m = re.match(r"(?:\w+ PTR )?\[(\w+)(?:\+0x([0-9a-f]+))?\]$", insn.src())
            if m and not insn.sym:
                return (m.group(1), int(m.group(2), 16) if m.group(2) else 0)
            if re.match(r"^\w+$", insn.src()) and depth < 3:
                return self.field_load(f, back, insn.src(), depth + 1)
            return None
        return None

    def null_field_text(self, frame, off):  # frame: the inline chain of frames at that pc
        """Name the struct member at ``off`` that is NULL, through a pointer local of the frame,
        and list our functions that store to that member."""
        member = None
        pairs = []
        for fr_ in frame:
            try:
                pairs += [(fr_, n) for n in fr_.locals()]
            except Exception:
                pass
        for frame_, n in pairs:
            try:
                o = frame_[n]
                if o.absent_ or o.type_.unaliased().kind != drgn.TypeKind.POINTER or not o.value_():
                    continue
                t = o.type_.unaliased().type.unaliased()
                if t.kind not in (drgn.TypeKind.STRUCT, drgn.TypeKind.UNION):
                    continue
                for mem in t.members:
                    if mem.name and mem.bit_offset // 8 == off and \
                            mem.type.unaliased().kind == drgn.TypeKind.POINTER:
                        if o.member_(mem.name).value_() == 0:
                            member = (n, mem.name, t.type_name())
                            break
            except Exception:
                continue
            if member:
                break
        if not member:
            return ""
        n, mname, tname = member
        text = " The NULL pointer is `%s->%s` (`%s`), which is NULL now." % (n, mname, tname)
        if off >= 0x20:
            writers = set()
            for ko in self.ours:
                for fn, i in ko.all_insns():
                    if i.mnem != "mov" or i.sym:
                        continue
                    m = re.match(r"QWORD PTR \[(\w+)\+0x([0-9a-f]+)\]$", i.dest())
                    if m and int(m.group(2), 16) == off and m.group(1) not in ("rsp", "rbp"):
                        writers.add(fn.name)
            if writers:
                names = sorted(writers)
                text += (" Your code that stores to a field at that offset (likely `%s`): %s. "
                         "Find which of them should have set it for this object and why it did "
                         "not run, or why the reader runs for an object that never gets it." % (
                             mname, ", ".join("`%s`" % w for w in names[:8]) +
                             (" and %d more" % (len(names) - 8) if len(names) > 8 else "")))
        return text

    def array_overrun(self, gname, off):
        """The pointer at ``gname``+off sits right after an array in the same struct: find our
        indexed stores into that array and a bound check that lets the index reach its length."""
        try:
            obj = self.prog.object(gname)
        except (LookupError, KeyError):
            return None
        t = obj.type_.unaliased()
        if t.kind not in (drgn.TypeKind.STRUCT, drgn.TypeKind.UNION):
            return None
        prev = None
        for m in t.members:
            moff = m.bit_offset // 8
            mt = m.type.unaliased()
            if mt.kind == drgn.TypeKind.ARRAY and mt.length and moff + drgn.sizeof(mt) == off:
                prev = (m.name, moff, mt.length, drgn.sizeof(mt.type))
        if not prev:
            return None
        aname, aoff, length, esize = prev
        try:
            fieldname = _member_path(obj, off).split(".", 1)[1]
        except IndexError:
            fieldname = "+%d" % off
        writers, checks = set(), set()
        for ko, f, i in self.refs_to(gname):
            if i.addend != aoff:
                continue
            m = re.match(r"(?:\w+ PTR )?\[(\w+)\*%d(?:\+0x0)?\]$" % esize, i.dest())
            if not m:
                continue
            writers.add(self.where(ko, f, i) + self.callers_text(f.name))
            k = f.insns.index(i)
            for back in range(k - 1, max(-1, k - 12), -1):
                b = f.insns[back]
                if b.mnem == "cmp" and b.src().startswith("0x"):
                    limit = int(b.src(), 16)
                    nxt = f.insns[back + 1].mnem if back + 1 < len(f.insns) else ""
                    allowed = limit if nxt in ("ja", "jg") else (limit - 1 if nxt in ("jae", "jge") else None)
                    if allowed is not None and allowed >= length:
                        checks.add("its bound check in %s lets the index reach %d, but `%s` has only %d "
                                   "entries (0 to %d)" % (self.where(ko, f, b), allowed, aname, length,
                                                          length - 1))
                    break
        text = ("`%s.%s` sits right after the array `%s.%s[%d]`, so writing `%s[%d]` overwrites it."
                % (gname, fieldname, gname, aname, length, aname, length))
        if writers:
            text += " Indexed writes into `%s`: %s." % (aname, ", ".join(sorted(writers)))
        if checks:
            text += " **Off by one:** %s. Fix the check to `index >= %d`." % ("; ".join(sorted(checks)), length)
        else:
            text += " Check every index into `%s` against %d." % (aname, length)
        return text

    def text_pointer(self, frames, addr):
        raw = struct.pack("<Q", addr)
        text_bytes = raw.rstrip(b"\0")
        printable = [c for c in text_bytes if 32 <= c < 127]
        k, fr = self.first_ours(frames)
        fname = _fname(frames[0])
        ms = None if fname else self.module_symbol(frames[0].pc)
        where_fault = "`%s`" % (fname or (ms[0] if ms else _hex(frames[0].pc)))
        vendor = self.module_of(frames[0].pc)
        if vendor and vendor not in self.ours_by_name:
            where_fault += " in `%s` (not your module, no debug info)" % vendor
        text = "**Bad pointer:** %s used the address %s, which is not a valid kernel address." % (
            where_fault, _hex(addr))
        if len(printable) >= 5:
            snippet = bytes(c if 32 <= c < 127 else 0x2e for c in raw).decode()
            text += ' Its bytes are text ("%s"), so the pointer was overwritten by, or read from, a string.' % snippet
        if fr is not None and k > 0:
            site = self.call_before(fr.pc)
            if site:
                ko, f, idx = site
                src = None
                for reg in ("rdi", "rsi"):
                    src = self.arg_source(f, idx, reg)
                    if src:
                        break
                text += " It was passed by %s" % self.where(ko, f, f.insns[idx])
                if src and src[0] == "field":
                    text += ", which read it from `%s->` (offset %d)" % (src[1], src[2])
                text += "."
                if src and src[0] in ("field", "global"):
                    text += self.describe_block(src[1])
        self.report.cause(text)
        if len(printable) >= 5:
            self.trace_text(raw)
        self.overrun_objects()
        self.focus_task(self.crashed.object if self.crashed else None, "crashed here")

    def bad_pointer(self, frames, addr):
        info = self.slab_info(addr)
        text = "**Bad pointer:** `%s` used %s." % (frames[0].name, _hex(addr))
        if info:
            text += info
        self.report.cause(text)

    def slab_info(self, addr):
        if slab_object_info is None:
            return ""
        try:
            info = slab_object_info(self.prog, addr)
        except Exception:
            return ""
        if info is None:
            return ""
        cache = info.slab_cache.name.string_().decode() if info.slab_cache else "?"
        state = "allocated" if getattr(info, "allocated", None) else "free"
        return " %s is in a %s object of slab cache `%s` (object at %s)." % (
            _hex(addr), state, cache, _hex(info.address))

    def describe_block(self, gname):
        """What the object a global points to holds now: free, or reused by something else."""
        try:
            ptr = self.prog.object(gname).value_()
        except (LookupError, KeyError, TypeError, ValueError):
            return ""
        if not ptr or slab_object_info is None:
            return ""
        try:
            info = slab_object_info(self.prog, ptr)
        except Exception:
            info = None
        if info is None:
            return ""
        cache = info.slab_cache.name.string_().decode() if info.slab_cache else "?"
        size = int(info.slab_cache.object_size) if info.slab_cache else 0
        data = self.read(info.address, min(size or 64, 128)) or b""
        out = " `%s` = %s, an object in slab cache `%s` (%d bytes)" % (gname, _hex(ptr), cache, size)
        if not getattr(info, "allocated", True):
            out += ", and that object is **free**: `%s` is a dangling pointer." % gname
        else:
            text = data.split(b"\0")[0]
            if len(text) >= 5 and _printable(text):
                src = self.text_source(text)
                out += (', and it now holds the text "%s"%s. A ring descriptor would not hold text: '
                        'the block was freed and handed out again, so `%s` is a dangling pointer.' % (
                            text.decode(), (" written by " + src) if src else "", gname))
            else:
                out += "."
        frees = self.frees_of(gname)
        if frees:
            out += " It is freed by %s" % ", ".join(frees)
            clears = self.stores_to(gname, zero=True)
            out += (", which never sets `%s` to NULL afterwards." % gname) if not clears else \
                   (" and cleared by %s." % ", ".join(sorted({self.where(*c) for c in clears})))
        return out

    def frees_of(self, gname):
        out = []
        for ko in self.ours:
            for f in ko.functions.values():
                for k, i in enumerate(f.insns):
                    if i.callee() in FREE_FUNCS:
                        src = self.arg_source(f, k, "rdi")
                        if src and src[1] == gname and src[0] in ("global",):
                            out.append(self.where(ko, f, i))
        return sorted(set(out))

    def text_source(self, text: bytes):
        """Which of our functions write this text: a string or format in our modules whose
        literal prefix matches it, and the code that refers to it."""
        for cut in (len(text), 16, 8, 6):
            needle = text[:cut]
            for ko in self.ours:
                for sec, off, sym in ko.find_text(needle):
                    users = self.users_of_text(ko, sec, off, sym)
                    if users:
                        return ", ".join(users)
            # A format string: match up to the first conversion.
        for ko in self.ours:
            for sec, data in ko.sections.items():
                if not sec.startswith(".rodata"):
                    continue
                for m in re.finditer(rb"[ -~]{4,}", data):
                    s = m.group(0)
                    if b"%" in s:
                        lit = s.split(b"%")[0]
                        if len(lit) >= 4 and text.startswith(lit):
                            users = self.users_of_text(ko, sec, m.start(), None)
                            if users:
                                return ", ".join(users) + ' (format "%s")' % s.decode()
        return None

    def users_of_text(self, ko, sec, off, sym):
        users = set()
        for f, i in ko.all_insns():
            for r in i.relocs:
                name = r[2]
                if sym and re.split(r"[+-]0x", name)[0] == sym:
                    users.add(self.where(ko, f, i))
                elif name.startswith(sec):
                    m = re.search(r"\+0x([0-9a-f]+)$", name)
                    if m and int(m.group(1), 16) == off:
                        users.add(self.where(ko, f, i))
        return sorted(users)

    def trace_text(self, raw):
        text = bytes(c for c in raw if 32 <= c < 127)
        for ko in self.ours:
            for sec, off, sym in ko.find_text(text):
                full = ko.string_at(sec, off, 200) or ""
                users = self.users_of_text(ko, sec, off, sym)
                if not users:
                    continue
                passes = []
                for u in users:
                    name = u.split("`")[1]
                    f = ko.functions.get(name)
                    if f:
                        passes += sorted({x.callee() for x in f.insns if x.callee() and not
                                          x.callee().startswith("__")})
                self.report.cause(
                    '**Where the text comes from:** it is part of "%s" (%d bytes with its NUL), %s'
                    'in `%s`. It is used by %s%s.' % (
                        full, len(full) + 1, ("the string `%s` " % sym) if sym else "a string ",
                        ko.name, ", ".join(users),
                        (" (which passes it to %s)" % ", ".join("`%s`" % p for p in passes)) if passes else ""))
                return

    def overrun_objects(self):
        """Slab objects our globals point to whose text runs past the end of the object."""
        if slab_object_info is None:
            return
        for ko in self.ours:
            for sname, ssec, svalue, size in ko.symbols:
                if ssec not in (".data", ".bss") or size < 8 or sname.startswith("."):
                    continue
                try:
                    obj = self.prog.object(sname)
                except (LookupError, KeyError):
                    continue
                data = self.read(obj.address_, min(size, 256)) if obj.address_ else None
                if not data:
                    continue
                for off in range(0, len(data) - 7, 8):
                    ptr = struct.unpack_from("<Q", data, off)[0]
                    if ptr >> 63 != 1:
                        continue
                    try:
                        info = slab_object_info(self.prog, ptr)
                    except Exception:
                        continue
                    if not info or not info.slab_cache:
                        continue
                    osize = int(info.slab_cache.object_size)
                    blob = self.read(info.address, osize + 64) or b""
                    text = blob.split(b"\0")[0]
                    if len(text) > osize and _printable(text[:osize]):
                        cache = info.slab_cache.name.string_().decode()
                        writer = self.text_source(text[:24]) or "?"
                        self.report.cause(
                            "**Overrun of a slab object:** `%s` points to a %d-byte object of cache "
                            "`%s` at %s that holds a %d-byte string (with its NUL), so the copy ran "
                            "%d bytes into the next object, whose first fields (a list pointer, ...) "
                            "were overwritten. The text is written by %s. Bound the copy by the "
                            "object size, or allocate the object from the text's length." % (
                                _member_path(obj, off), osize, cache, _hex(info.address),
                                len(text) + 1, len(text) + 1 - osize, writer))
                        return


    # ----- stack overflow

    def stack_overflow(self):
        frames = self.fault_frames()
        names = [f.name for f in frames if f.name]
        ours = {n for ko in self.ours for n in ko.functions}
        counts = {}
        for n in names:
            if n in ours:
                counts[n] = counts.get(n, 0) + 1
        if not counts:
            self.report.cause("**Kernel stack overflow:** the task ran off the end of its stack. "
                              "No function of yours repeats on it; look at the deepest frames.")
            return
        rec, depth = max(counts.items(), key=lambda kv: kv[1])
        text = ("**Kernel stack overflow from recursion:** `%s` calls itself %d times on the stack "
                "of %s until the stack guard page was hit." % (
                    rec, depth, self.task_label(self.crashed.object) if self.crashed else "?"))
        # The outermost call into the recursion, and what it was given.
        outer = None
        for k in range(len(frames) - 1, -1, -1):
            if frames[k].name == rec:
                outer = frames[k + 1] if k + 1 < len(frames) else None
                break
        cycle = None
        if outer is not None:
            site = self.call_before(outer.pc)
            if site:
                ko, f, idx = site
                src = self.arg_source(f, idx, "rdi")
                text += " The first call is in %s" % self.where(ko, f, f.insns[idx])
                if src and src[0] == "global":
                    text += ", on `%s`." % src[1]
                    cycle = self.find_cycle(src[1])
                else:
                    text += "."
        if cycle:
            path, member, back_to, gname = cycle
            text += (" Walking `%s` finds a cycle: %s, which points back to %s. A walk that "
                     "follows the links never reaches the end, so the recursion has no bottom." % (
                         gname, " -> ".join(path), back_to))
            writers = self.field_writers(gname, member)
            if writers:
                text += " The link that closes the loop (`%s`) is written by %s." % (
                    member[0], ", ".join(writers))
        else:
            text += " If the data it walks has a loop, the recursion never ends; otherwise it is too deep for a kernel stack (make it iterative)."
        self.report.cause(text)

    def find_cycle(self, gname, limit=5000):
        """A cycle in the structure a global points to, following pointer members to the same
        struct type: (path labels, (member name, offset), label of the node it returns to,
        gname)."""
        try:
            root = self.prog.object(gname)
        except (LookupError, KeyError):
            return None
        t = root.type_.unaliased()
        if t.kind != drgn.TypeKind.POINTER:
            return None
        node_t = t.type.unaliased()
        if node_t.kind != drgn.TypeKind.STRUCT:
            return None
        links = []
        for m in node_t.members:
            mt = m.type.unaliased()
            same = node_t.type_name()
            if mt.kind == drgn.TypeKind.POINTER and mt.type.unaliased().type_name() == same:
                links.append((m.name, m.bit_offset // 8, None))
            elif mt.kind == drgn.TypeKind.ARRAY and mt.type.unaliased().kind == drgn.TypeKind.POINTER \
                    and mt.type.unaliased().type.unaliased().type_name() == same and mt.length:
                for i in range(mt.length):
                    links.append(("%s[%d]" % (m.name, i), m.bit_offset // 8 + 8 * i, None))
        start = root.value_()
        seen = set()
        path = [(start, gname)]
        on_path = {start: 0}
        stack = [iter(links)]
        while stack and len(seen) < limit:
            node = path[-1][0]
            try:
                name, off, _ = next(stack[-1])
            except StopIteration:
                stack.pop()
                on_path.pop(path.pop()[0], None)
                continue
            nxt = self.u64(node + off)
            if not nxt:
                continue
            if nxt in on_path:
                labels = [path[0][1]] + [p[1] for p in path[1:]] + [name]
                back = path[on_path[nxt]][1] if on_path[nxt] else gname
                return labels, (name, off), "%s (%s)" % (back, _hex(nxt)), gname
            if nxt in seen:
                continue
            seen.add(nxt)
            on_path[nxt] = len(path)
            path.append((nxt, name))
            stack.append(iter(links))
        return None

    def field_writers(self, gname, member):
        """Our code that stores the value of ``gname`` into a field at the member's offset."""
        name, off = member
        out = set()
        for ko, f, i in self.refs_to(gname):
            for k, x in enumerate(f.insns):
                if x.mnem != "mov":
                    continue
                m = re.match(r"QWORD PTR \[(\w+)(?:\+0x([0-9a-f]+))?\]$", x.dest())
                if not m or x.sym:
                    continue
                o = int(m.group(2), 16) if m.group(2) else 0
                if o != off:
                    continue
                src = self.arg_source(f, k, x.src())
                if src and src[1] == gname:
                    out.add(self.where(ko, f, x) + self.callers_text(f.name))
        return sorted(out)

    # ----- warnings turned into panics

    def function_named(self, name):
        for ko in self.ours:
            if name in ko.functions:
                return ko.functions[name]
        return None

    def tail_chain(self, start, target, depth=5):
        """Our functions from ``start`` through tail jumps (and calls) to one that jumps to or
        calls ``target``: the frames a tail call removed from the stack."""
        f = self.function_named(start)
        if f is None or depth == 0:
            return []
        callees = [x.callee() for x in f.insns if x.callee()]
        if target in callees:
            return [start]
        for x in f.insns:
            if x.mnem == "jmp" and x.callee() and x.callee() != "__x86_return_thunk":
                rest = self.tail_chain(x.callee(), target, depth - 1)
                if rest:
                    return [start] + rest
        return []

    def warning(self):
        frames = self.fault_frames()
        m = re.search(r"refcount_t: ([^\n]+)", self.dmesg)
        names = [f.name for f in frames]
        k, fr = self.first_ours(frames)
        if m is None or fr is None:
            return
        hit = self.func_of(fr.pc - (1 if k else 0))
        if not hit:
            return
        ko, put_fn, off = hit
        # Tail calls hide frames: the call that returns into our frame may have jumped on
        # through several of our functions before reaching the kernel function that warned.
        chain_tail = []
        if k:
            site = self.call_before(fr.pc)
            warn_fn = frames[k - 1].name if k >= 1 else None
            if site:
                ko2, f2, idx = site
                first = f2.insns[idx].callee()
                chain_tail = self.tail_chain(first, warn_fn) if first else []
                if chain_tail:
                    put_fn = self.function_named(chain_tail[-1]) or put_fn
        kind = m.group(1).strip().rstrip(".")
        text = ("**Reference count dropped once too often** (`refcount_t: %s`, made a panic by "
                "panic_on_warn): %s drops the last reference" % (kind, self.where(ko, put_fn)))
        chain = [f.name for f in frames[k:] if f.name in {n for kk in self.ours for n in kk.functions}]
        if chain_tail:
            chain = list(reversed(chain_tail[:-1])) + chain
        if chain:
            text += ", called from %s" % " <- ".join("`%s`" % c for c in chain[:4])
        text += "."
        # Every place in our code that drops a reference through the same function.
        droppers = self.calls_to(put_fn.name)
        others = [(kk, f, i) for kk, f, i in droppers if not chain or f.name != chain[0]]
        if others:
            descr = []
            for kk, f, i in others:
                exits = [x for x in f.insns if x.off > i.off and x.mnem.startswith("ret")]
                descr.append(self.where(kk, f, i))
            text += " The same reference is also dropped by %s." % ", ".join(sorted(set(descr)))
            # A caller that calls both droppers: the object is released twice on that path.
            both = []
            names_drop = {f.name for kk, f, i in droppers}
            for kk in self.ours:
                for f in kk.functions.values():
                    called = [x for x in f.insns if x.callee() in names_drop]
                    if len({x.callee() for x in called}) >= 2:
                        both.append("%s calls %s" % (self.where(kk, f), ", then ".join(
                            "`%s` (%s)" % (x.callee(), self.line(self.func_addr(f.name) + x.off - f.start) or "?")
                            for x in called)))
            if both:
                text += (" On one path both run: %s. The first one already gave up the caller's "
                         "reference (an error path that puts what it did not get), so the second "
                         "drops it below zero; the object was freed in between." % "; ".join(both))
        self.report.cause(text)
        self.focus_task(self.crashed.object if self.crashed else None, "crashed here")

    # ----- hangs

    def all_stuck(self):
        """Tasks that are running on a CPU, or in D state, with their stacks."""
        out = []
        cpus = {}
        for cpu in for_each_possible_cpu(self.prog):
            try:
                t = cpu_curr(self.prog, cpu)
                cpus[t.value_()] = cpu
            except Exception:
                pass
        for t in self.tasks:
            try:
                state = task_state_to_char(t)
            except Exception:
                state = "?"
            on_cpu = t.value_() in cpus
            if state != "D" and not on_cpu:
                continue
            try:
                frames = list(self.prog.stack_trace(t))
            except Exception:
                frames = []
            out.append((t, state, cpus.get(t.value_()), frames))
        return out

    def lock_arg(self, frames, names):
        for f in frames:
            if f.name in names:
                for n in ("lock", "mutex"):
                    try:
                        v = f[n]
                        if not v.absent_:
                            return v.value_(), f
                    except (KeyError, LookupError, ValueError):
                        continue
        return None, None

    def task_label(self, t):
        return "`%s` (pid %d)" % (t.comm.string_().decode("utf-8", "replace"), int(t.pid))

    def our_site(self, frames):
        """The innermost frame that is a function of ours (not code inlined into it)."""
        names = {n for ko in self.ours for n in ko.functions}
        for f in frames:
            if f.name in names and self.is_ours_frame(f):
                return f
        return None

    def held_before(self, frame, kinds):
        """Locks our function took before the point where this frame is, and has not
        released yet: the lock calls before it, minus the unlock calls."""
        hit = self.func_of(frame.pc - 1)
        if not hit:
            return []
        ko, f, off = hit
        held = []
        for k, i in enumerate(f.insns):
            if i.off >= off - 4:
                break
            callee = i.callee()
            if callee not in LOCK_FUNCS_SPIN + MUTEX_LOCK + UNLOCK_FUNCS_SPIN + MUTEX_UNLOCK:
                continue
            src = self.arg_source(f, k, "rdi")
            if not src or not self.lock_type(src[1], kinds):
                continue
            if callee in LOCK_FUNCS_SPIN + MUTEX_LOCK:
                if src[1] not in held:
                    held.append(src[1])
            elif src[1] in held:
                held.remove(src[1])
        return held

    def lock_type(self, sym, kinds):
        try:
            t = self.prog.object(sym).type_
        except (LookupError, KeyError):
            return False
        name = t.type_name()
        return any(k in name for k in kinds)

    def lock_name(self, addr):
        s = self.sym(addr)
        if s and s.address == addr:
            return s.name
        if s:
            return "%s+0x%x" % (s.name, addr - s.address)
        return _hex(addr)

    def spin_hang(self, quiet=False):
        stuck = self.all_stuck()
        waits = {}  # task -> (lock name, our frame)
        for t, state, cpu, frames in stuck:
            lock, _f = self.lock_arg(frames, ("queued_spin_lock_slowpath", "virt_spin_lock", "spin_lock",
                                              "_raw_spin_lock", "do_raw_spin_lock"))
            if lock is None:
                continue
            site = self.our_site(frames)
            waits[t.value_()] = (t, cpu, self.lock_name(lock), site)
        if not waits:
            if not quiet:
                self.report.cause("**Soft lockup:** a CPU ran kernel code without scheduling, but no "
                                  "task is waiting for a spin lock. Look at the stacks below.")
            return
        # A lock taken by code that an interrupt or softirq on the same CPU interrupted: the
        # handler spins on a lock that the code under it holds.
        names = {n for ko in self.ours for n in ko.functions}
        for t, state, cpu, frames in stuck:
            key = t.value_()
            if key not in waits:
                continue
            lock = waits[key][2]
            site = waits[key][3]
            past_site = False
            for f in frames:
                if f is site or (site is not None and f.pc == site.pc and f.name == site.name):
                    past_site = True
                    continue
                if not past_site or f.name not in names or not self.is_ours_frame(f):
                    continue
                if lock in self.held_before(f, ("spinlock", "raw_spinlock")):
                    ctx = "an interrupt"
                    between = [x.name for x in frames if x.name]
                    if any(n in between for n in ("call_timer_fn", "run_timer_softirq", "__run_timers")):
                        ctx = "a timer callback (softirq)"
                    elif any(n and "softirq" in n for n in between):
                        ctx = "a softirq"
                    self.report.cause(
                        "**Spin lock taken again on the same CPU by %s:** %s on CPU %s holds `%s` in %s; "
                        "%s ran on top of it on that CPU, and %s spins on the same lock. It can never "
                        "get it: the holder cannot run until the handler returns. Take `%s` with "
                        "spin_lock_bh() (softirq) or spin_lock_irqsave() (hard interrupt) in %s, so "
                        "the handler cannot run while it is held%s." % (
                            ctx, self.task_label(t), cpu, lock, self.frame_where(f), ctx,
                            self.frame_where(site), lock, "`%s`" % f.name, self.lock_users_text([lock])))
                    self.focus_task(t, "spins on `%s` it already holds" % lock)
                    return
        holds = {}
        for key, (t, cpu, lock, site) in waits.items():
            holds[key] = self.held_before(site, ("spinlock", "raw_spinlock")) if site else []
        holder_of = {}
        for key, locks in holds.items():
            for l in locks:
                holder_of[l] = key
        # Find a cycle.
        for start in waits:
            seen = []
            k = start
            while k is not None and k not in seen:
                seen.append(k)
                k = holder_of.get(waits[k][2])
            if k is not None and k == start and len(seen) > 1:
                parts = []
                for key in seen:
                    t, cpu, lock, site = waits[key]
                    parts.append("%s on CPU %s holds %s and spins on `%s` in %s" % (
                        self.task_label(t), cpu, ", ".join("`%s`" % h for h in holds[key]), lock,
                        self.frame_where(site)))
                self.report.cause(
                    "**Spin lock deadlock (ABBA):** %s. The two functions take the same locks in "
                    "opposite orders, so each CPU waits forever for the lock the other holds and "
                    "the soft-lockup watchdog fired. Take the locks in one fixed order everywhere%s." % (
                        "; ".join(parts), self.lock_users_text([waits[k][2] for k in seen])))
                for key in seen:
                    self.focus_task(waits[key][0], "spins on `%s`" % waits[key][2])
                return
        for key, (t, cpu, lock, site) in waits.items():
            self.report.cause("**Spinning on a spin lock:** %s on CPU %s waits for `%s` in %s; no "
                              "task in the dump holds it in our code%s." % (
                                  self.task_label(t), cpu, lock, self.frame_where(site),
                                  self.lock_users_text([lock])))
            self.focus_task(t, "spins on `%s`" % lock)

    def frame_where(self, frame):
        if frame is None:
            return "?"
        line = self.line(frame.pc - 1)
        return "`%s` (%s)" % (frame.name, line) if line else "`%s`" % frame.name

    def lock_users_text(self, locks):
        out = []
        for l in locks:
            users = sorted({self.where(ko, f, i) for ko, f, i in self.refs_to(l)
                            if not f.name.startswith(("init_module", "__"))})
            if users:
                out.append("`%s` is used by %s" % (l, ", ".join(users)))
        return (" (" + "; ".join(out) + ")") if out else ""

    def mutex_hang(self, quiet=False):
        stuck = self.all_stuck()
        waits = {}
        for t, state, cpu, frames in stuck:
            lock, _f = self.lock_arg(frames, ("__mutex_lock_common", "__mutex_lock", "mutex_lock",
                                              "__mutex_lock_slowpath"))
            if lock is None:
                continue
            waits[t.value_()] = (t, lock, self.our_site(frames))
        if not waits:
            if not quiet:
                self.report.cause("**Hung task:** a task slept in D state too long, but it is not "
                                  "waiting for a mutex. Look at the stacks below.")
            return
        owners = {}
        for key, (t, lock, site) in waits.items():
            try:
                o = mutex_owner(Object(self.prog, "struct mutex *", value=lock))
                owners[lock] = o if o.value_() else None
            except Exception:
                owners[lock] = None
        live = {t.value_() for t in self.tasks}
        # Deadlock cycles: task -> lock -> owner -> lock it waits for -> ...
        done = set()
        for start in waits:
            seen = []
            k = start
            while k in waits and k not in seen:
                seen.append(k)
                o = owners.get(waits[k][1])
                k = o.value_() if o is not None else None
            if k == start and len(seen) > 1 and start not in done:
                done.update(seen)
                parts = []
                for key in seen:
                    t, lock, site = waits[key]
                    held = [self.lock_name(l) for l, o in owners.items() if o is not None and o.value_() == key]
                    parts.append("%s holds %s and waits for `%s` in %s" % (
                        self.task_label(t), ", ".join("`%s`" % h for h in held) or "?",
                        self.lock_name(lock), self.frame_where(site)))
                behind = [w for w in waits if w not in seen]
                behind_text = ""
                if behind:
                    behind_text = " %d more task(s) wait behind them (%s)." % (
                        len(behind), ", ".join(sorted({"`%s`" % self.lock_name(waits[w][1]) for w in behind})))
                self.report.cause(
                    "**Mutex deadlock:** %s. The locks are taken in opposite orders: take them in one "
                    "fixed order everywhere%s.%s" % (
                        "; ".join(parts),
                        self.lock_users_text(sorted({self.lock_name(waits[k][1]) for k in seen})),
                        behind_text))
                for key in seen:
                    self.focus_task(waits[key][0], "waits for `%s`" % self.lock_name(waits[key][1]))
        # An owner that is itself waiting for work to finish, while the worker running that
        # work waits for the owner's mutex.
        for key, (t, lock, site) in waits.items():
            o = owners.get(lock)
            if o is None or o.value_() in waits or key in done:
                continue
            try:
                oframes = list(self.prog.stack_trace(o))
            except Exception:
                continue
            work, wf = self.lock_arg(oframes, ("__flush_work", "flush_work", "__flush_work.isra.0",
                                               "start_flush_work"))
            if work is None:
                for f in oframes:
                    if f.name and "flush_work" in f.name:
                        try:
                            v = f["work"]
                            if not v.absent_:
                                work, wf = v.value_(), f
                        except (KeyError, LookupError):
                            pass
            if work is None:
                continue
            running = self.worker_current_work(t)
            wname = self.lock_name(work)
            wfn = None
            try:
                wfn = self.name_of(Object(self.prog, "struct work_struct *", value=work).func.value_())
            except Exception:
                pass
            osite = self.our_site(oframes)
            text = ("**Deadlock between a lock and a work flush:** %s holds `%s` and waits in "
                    "flush_work() for `%s`%s to finish, in %s. %s %s, which waits for `%s` in %s, so "
                    "the work can never finish." % (
                        self.task_label(o), self.lock_name(lock), wname,
                        (" (`%s`)" % wfn) if wfn else "", self.frame_where(osite),
                        "That work is running on" if running == work else "Its worker is",
                        self.task_label(t), self.lock_name(lock), self.frame_where(site)))
            text += (" Do not flush (or cancel_work_sync) a work item while holding a lock its "
                     "function takes: drop the lock before flushing.%s" % self.lock_users_text([self.lock_name(lock)]))
            self.report.cause(text)
            done.add(key)
            self.focus_task(o, "flushes `%s` holding `%s`" % (wname, self.lock_name(lock)))
            self.focus_task(t, "waits for `%s`" % self.lock_name(lock))
        # Owners that are gone.
        reported = set()
        for key, (t, lock, site) in waits.items():
            o = owners.get(lock)
            if o is None or lock in reported or key in done:
                continue
            gone = o.value_() not in live
            try:
                dead = task_state_to_char(o) in ("X", "Z") or int(o.exit_state) != 0
            except Exception:
                dead = gone
            reused = False
            if not (gone or dead):
                # The owner's task_struct may have been freed and handed to a new task (often a
                # kworker): that task runs none of our code and is not waiting for anything ours.
                try:
                    oframes = list(self.prog.stack_trace(o))
                except Exception:
                    oframes = []
                if oframes and not any(self.is_ours_frame(f) for f in oframes) and \
                        o.value_() not in waits:
                    reused = True
                else:
                    continue
            reported.add(lock)
            name = self.lock_name(lock)
            waiters = [w for w in waits.values() if w[1] == lock]
            try:
                comm = o.comm.string_().decode("utf-8", "replace")
                pid = int(o.pid)
            except Exception:
                comm, pid = "?", 0
            if reused:
                text = ("**Mutex owner is gone:** %d task(s) wait for `%s` (%s). The mutex's owner "
                        "field points to a task_struct now used by `%s` (pid %d), which runs none of "
                        "your code and holds nothing of yours: the task that locked the mutex exited "
                        "while holding it, and its task_struct was reused, so nobody will unlock it."
                        % (len(waiters), name, ", ".join(self.task_label(w[0]) for w in waiters[:4]),
                           comm, pid))
            else:
                text = ("**Mutex owner is gone:** %d task(s) wait for `%s` (%s), but its owner `%s` (pid %d) "
                        "has exited: it returned or exited while holding the mutex, so nobody will "
                        "unlock it." % (len(waiters), name, ", ".join(self.task_label(w[0]) for w in waiters[:4]),
                                        comm, pid))
            text += self.unlock_missing(name)
            self.report.cause(text)
            for w in waiters[:3]:
                self.focus_task(w[0], "waits for `%s`" % name)

    def worker_current_work(self, task):
        """The work item a kworker is running, or None."""
        try:
            from drgn.helpers.linux.kthread import kthread_data
            worker = Object(self.prog, "struct worker *", value=kthread_data(task).value_())
            return worker.current_work.value_() or None
        except Exception:
            return None

    def unlock_missing(self, lock):
        out = []
        for ko in self.ours:
            for f in ko.functions.values():
                for k, i in enumerate(f.insns):
                    if i.callee() not in MUTEX_LOCK:
                        continue
                    src = self.arg_source(f, k, "rdi")
                    if not src or src[1] != lock:
                        continue

                    def stop(x, f=f):
                        if x.callee() in MUTEX_UNLOCK:
                            idx = f.insns.index(x)
                            s = self.arg_source(f, idx, "rdi")
                            return bool(s and s[1] == lock)
                        return False
                    exits = self.paths_without(f, k + 1, stop)
                    for ex, branch in exits:
                        out.append("%s returns without unlocking it (the path through %s)" % (
                            self.where(ko, f, i), self.line(self.func_addr(f.name) + (branch or ex).off - f.start)
                            if self.func_addr(f.name) else "?"))
        if not out:
            users = self.lock_users_text([lock])
            return (" Code that takes it:%s." % users) if users else ""
        return " " + "; ".join(sorted(set(out))) + ". Unlock on every return path (or use a guard)."

    # ----- output

    def focus_task(self, t, why):
        if t is None:
            return
        if all(x[0].value_() != t.value_() for x in self.focus):
            self.focus.append((t, why))

    def render_stack(self, t, crashed=False):
        try:
            frames = self.fault_frames() if crashed else list(self.prog.stack_trace(t))
        except Exception:
            return ["  (no stack)"]
        lines = []
        for k, f in enumerate(frames[:MAX_TASK_FRAMES]):
            ms = None if _fname(f) else self.module_symbol(f.pc)
            name = _fname(f) or ("%s+0x%x" % ms if ms else _hex(f.pc))
            mod = self.module_of(f.pc)
            line = self.line(f.pc - (0 if k == 0 else 1)) if mod in self.ours_by_name else None
            tag = " [%s]" % mod if mod and mod != "kernel" else ""
            lines.append("  #%d %s%s%s" % (k, name, tag, (" at " + line) if line else ""))
        if len(frames) > MAX_TASK_FRAMES:
            lines.append("  ... %d more" % (len(frames) - MAX_TASK_FRAMES))
        return lines

    def render(self):
        out = []
        panic = self.panic_line() or "?"
        out.append("## Kernel crash triage: Linux %s, %s" % (self.release, panic))
        out.append("")
        if self.oops:
            first = self.oops.splitlines()[0].split("]", 1)[-1].strip()
            out.append("Kernel log: `%s`" % first)
        if self.crashed is not None:
            try:
                ct = self.crashed.object
                out.append("Panicking task: %s" % self.task_label(ct))
            except Exception:
                pass
        out.append("")
        out.append("### Most likely cause")
        if self.report.causes:
            for c in self.report.causes:
                out.append("- " + c)
        else:
            out.append("- Nothing conclusive was found automatically. Read the stacks below and the "
                       "kernel log (`dmesg` in the debugger).")
        out.append("")
        ours = ", ".join("%s%s" % (k.name, "" if k.has_debug_info() else " (no debug info)") for k in self.ours)
        others = []
        try:
            from drgn.helpers.linux.module import for_each_module
            for m in for_each_module(self.prog):
                n = m.name.string_().decode()
                if n not in self.ours_by_name:
                    others.append(n)
        except Exception:
            pass
        out.append("Your modules (debug info): %s" % (ours or "none found next to the dump"))
        if len(others) > 15:
            # A machine with hundreds of modules: name only those on the stacks shown.
            involved = set()
            stacks = []
            try:
                stacks.append(self.fault_frames())
            except Exception:
                pass
            for t, _why in self.focus:
                try:
                    stacks.append(list(self.prog.stack_trace(t)))
                except Exception:
                    pass
            for frames in stacks:
                for fr in frames:
                    m = self.module_of(fr.pc)
                    if m and m in others:
                        involved.add(m)
            rest = len(others) - len(involved)
            out.append("Other modules on these stacks (not yours, no debug info): %s; %d more loaded" % (
                ", ".join(sorted(involved)) or "none", rest))
        elif others:
            out.append("Other modules (not yours, no debug info): %s" % ", ".join(sorted(others)))
        gone = self.last_unloaded()
        if gone:
            out.append("Last module unloaded: %s" % gone)
        out.append("")
        if self.crashed is not None and self.oops and not re.search(r"blocked for more than|soft lockup", self.oops):
            out.append("### Stack of the crashing task (from the faulting instruction)")
            out += self.render_stack(None, crashed=True)
            out.append("")
        if self.focus:
            out.append("### Tasks worth a look")
            for t, why in self.focus[:6]:
                out.append("%s, %s:" % (self.task_label(t), why))
                out += self.render_stack(t)
            out.append("")
        out.append("### Next")
        out.append("- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers "
                   "imported), for example `print(prog['g_name'])` or "
                   "`for t in for_each_task(prog): ...`; `dmesg()` is the kernel log's last 80 lines (`dmesg(0)` all of it).")
        return "\n".join(out)


def picture(tr: "Triage") -> dict:
    """What the crash map draws (see crash_map): the crashing task's stack, the tasks the
    analyses flagged, and the report's sentences."""
    def path_line(addr):
        try:
            loc = list(tr.prog.source_location(addr))
        except (LookupError, AttributeError, ValueError, TypeError):
            return None
        best = next((f for f in loc if f.filename and not f.filename.endswith(".h")
                     and "/include/" not in f.filename), loc[0] if loc else None)
        return "%s:%d" % (best.filename, best.line) if best and best.filename else None

    def frames(fs):
        out = []
        for k, f in enumerate(fs[:40]):
            ms = None if _fname(f) else tr.module_symbol(f.pc)
            name = _fname(f) or ("%s+0x%x" % ms if ms else _hex(f.pc))
            mod = tr.module_of(f.pc)
            ours = mod in tr.ours_by_name
            out.append({"name": name if not mod or mod == "kernel" else "%s!%s" % (mod, name),
                        "source": path_line(f.pc - (0 if k == 0 else 1)) if ours else None, "user": ours,
                        "module": mod or "vmlinux"})
        return out

    def pid(t):
        try:
            return int(t.pid)
        except Exception:
            return None

    def comm(t):
        try:
            return t.comm.string_().decode("utf-8", "replace")
        except Exception:
            return "?"

    threads = []
    crashed = tr.crashed.object if tr.crashed is not None else None
    hang = bool(re.search(r"blocked for more than|soft lockup|hard LOCKUP", tr.oops or ""))
    if crashed is not None:
        try:
            fs = tr.fault_frames() if not hang else list(tr.prog.stack_trace(crashed))
        except Exception:
            fs = []
        # khungtaskd only reports a task that is blocked: the hang is in the tasks it names.
        reporter = comm(crashed) in ("khungtaskd",) or bool(re.search(r"blocked for more than", tr.oops or ""))
        threads.append({"ids": [pid(crashed)], "aliases": ["pid %d" % pid(crashed), "`%s`" % comm(crashed)],
                        "title": "%s (pid %d)" % (comm(crashed), pid(crashed)),
                        "label": "reported the hang" if reporter else "panicking task", "event": not reporter,
                        "important": True, "frames": frames(fs)})
    for t, why in tr.focus[:8]:
        if crashed is not None and t.value_() == crashed.value_():
            if threads[0]["event"]:
                threads[0]["label"] = why
            continue
        try:
            fs = list(tr.prog.stack_trace(t))
        except Exception:
            fs = []
        threads.append({"ids": [pid(t)], "aliases": ["pid %d" % pid(t)],
                        "title": "%s (pid %d)" % (comm(t), pid(t)), "label": why, "important": True,
                        "frames": frames(fs)})
    facts = []
    first = (tr.oops or "").splitlines()[0].split("]", 1)[-1].strip() if tr.oops else ""
    if first:
        facts.append("The kernel log says: `%s`" % first.replace("`", "'"))
    panic = tr.panic_line()
    if panic and panic not in first:
        facts.append("Then: `%s`" % panic.replace("`", "'"))
    if crashed is not None:
        facts.append("The panicking task is %s." % tr.task_label(crashed))
    return {
        "title": "Linux %s, %s" % (tr.release, (first or panic or "kernel dump")[:80]),
        "platform": "linux-kernel",
        "thread_count": len(tr.tasks),
        "user_modules": [k.name for k in tr.ours],
        "facts": facts,
        "findings": list(tr.report.causes),
        "notes": [],
        "warnings": [],
        "threads": threads,
        "links": [],
        "sequence": [],
    }


def _swap(v, tn):
    """drgn reads __le/__be typedefs as plain integers in host (little-endian) order."""
    if tn.startswith("__be"):
        size = int(tn[4:]) // 8
        return int.from_bytes(v.to_bytes(size, "little"), "big")
    return v


def _fname(frame):
    """A frame's function name, or None when drgn only has the address."""
    name = frame.name
    return None if not name or name.startswith("0x") else name


def _reg64(reg):
    reg = reg.strip()
    table = {"eax": "rax", "ax": "rax", "al": "rax", "ebx": "rbx", "bx": "rbx", "bl": "rbx",
             "ecx": "rcx", "cx": "rcx", "cl": "rcx", "edx": "rdx", "dx": "rdx", "dl": "rdx",
             "esi": "rsi", "si": "rsi", "sil": "rsi", "edi": "rdi", "di": "rdi", "dil": "rdi",
             "ebp": "rbp", "bp": "rbp", "bpl": "rbp", "esp": "rsp"}
    if reg in table:
        return table[reg]
    m = re.match(r"^(r\d+)[dwb]?$", reg)
    if m:
        return m.group(1)
    return reg


def _member_path(obj: Object, off: int) -> str:
    """``name[i].field`` for a byte offset into a global."""
    name = obj.name if hasattr(obj, "name") else None
    path = ""
    t = obj.type_
    try:
        while True:
            t = t.unaliased() if hasattr(t, "unaliased") else t
            if t.kind == drgn.TypeKind.ARRAY:
                esize = drgn.sizeof(t.type)
                idx = off // esize
                path += "[%d]" % idx
                off -= idx * esize
                t = t.type
                continue
            if t.kind in (drgn.TypeKind.STRUCT, drgn.TypeKind.UNION):
                best = None
                for m in t.members:
                    if m.name and m.bit_offset // 8 <= off < m.bit_offset // 8 + drgn.sizeof(m.type):
                        best = m
                        break
                if best is None:
                    break
                path += "." + best.name
                off -= best.bit_offset // 8
                t = best.type
                continue
            break
    except Exception:
        pass
    base = None
    try:
        base = obj.prog_.symbol(obj.address_).name
    except Exception:
        base = name or "?"
    return base + path + ("+%d" % off if off else "")


def find_kos(folder: str) -> List[str]:
    return sorted(os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".ko"))


def find_vmlinux(folder: str) -> Optional[str]:
    for f in sorted(os.listdir(folder)):
        if f.startswith("vmlinux") and not f.endswith((".gz", ".xz")):
            return os.path.join(folder, f)
    return None


def open_vmcore(vmcore: str, vmlinux: Optional[str] = None, modules: Optional[List[str]] = None):
    """A drgn Program for a vmcore, with vmlinux and the .ko files next to it loaded."""
    folder = os.path.dirname(os.path.abspath(vmcore))
    vmlinux = vmlinux or find_vmlinux(folder)
    kos = modules if modules is not None else find_kos(folder)
    prog = drgn.Program()
    prog.set_core_dump(vmcore)
    paths = ([vmlinux] if vmlinux else []) + kos
    try:
        prog.load_debug_info(paths, default=not vmlinux)
    except drgn.MissingDebugInfoError:
        pass
    return prog, vmlinux, kos


def triage(prog: drgn.Program, kos: List[str], folder: str) -> str:
    ours, others = [], []
    for path in kos:
        try:
            ko = KoFile(path)
        except OSError:
            continue
        (ours if ko.has_debug_info() else others).append(ko)
    return Triage(prog, ours, folder, others).run()


def triage_picture(prog: drgn.Program, kos: List[str], folder: str) -> dict:
    ours, others = [], []
    for path in kos:
        try:
            ko = KoFile(path)
        except OSError:
            continue
        (ours if ko.has_debug_info() else others).append(ko)
    tr = Triage(prog, ours, folder, others)
    tr.run()
    return picture(tr)


def main(argv=None):  # pragma: no cover - manual use
    import sys
    argv = argv or sys.argv[1:]
    prog, vmlinux, kos = open_vmcore(argv[0])
    print(triage(prog, kos, os.path.dirname(os.path.abspath(argv[0]))))


if __name__ == "__main__":  # pragma: no cover
    main()


class VmcoreSession:
    """A drgn program over one kernel dump, for the MCP server: the triage, and drgn Python
    run against the dump."""

    is_live_session = False

    def __init__(self, vmcore: str, vmlinux: Optional[str] = None, modules: Optional[List[str]] = None):
        if not os.path.isfile(vmcore):
            raise FileNotFoundError(f"vmcore not found: {vmcore}")
        self.vmcore = os.path.abspath(vmcore)
        self.folder = os.path.dirname(self.vmcore)
        self.prog, self.vmlinux, self.kos = open_vmcore(self.vmcore, vmlinux, modules)
        self.namespace = None

    def triage(self) -> str:
        return triage(self.prog, self.kos, self.folder)

    def picture(self) -> dict:
        return triage_picture(self.prog, self.kos, self.folder)

    def dmesg(self, lines: int = 80) -> str:
        """The kernel log's last `lines` lines (all of it for 0), as text."""
        text = get_dmesg(self.prog).decode("utf-8", "replace")
        return "\n".join(text.splitlines()[-lines:]) if lines else text

    def run(self, code: str, limit: int = 20000) -> str:
        """Run drgn Python (statements, or an expression whose value is printed)."""
        import contextlib
        import io
        if self.namespace is None:
            ns = {"prog": self.prog, "drgn": drgn}
            exec("from drgn import *\nfrom drgn.helpers.common import *\n"
                 "from drgn.helpers.linux import *", ns)
            ns["dmesg"] = self.dmesg
            self.namespace = ns
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                try:
                    value = eval(compile(code, "<drgn>", "eval"), self.namespace)
                    if value is not None:
                        print(value)
                except SyntaxError:
                    exec(compile(code, "<drgn>", "exec"), self.namespace)
            except Exception as e:  # report it as output: the model fixes its code
                print("%s: %s" % (type(e).__name__, e))
        text = out.getvalue()
        if len(text) > limit:
            head = limit // 3
            text = (text[:head] + "\n... (%d characters cut; print less, or slice) ...\n"
                    % (len(text) - limit) + text[-(limit - head):])
        return text

    def shutdown(self):
        self.prog = None
        self.namespace = None
