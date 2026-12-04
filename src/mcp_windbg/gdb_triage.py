"""Triage of a Linux core dump, run inside gdb's own Python.

The cdb triage parses debugger text because WinDbg has no in-process scripting that a dump
session can rely on. gdb has one: this module is loaded into the gdb that holds the core
(``source`` or ``python exec``), reads threads, frames, registers and memory through the
``gdb`` module, and prints one report. It imports nothing outside the standard library, so it
runs in whatever Python gdb was built against.

What it reads:

- the signal and, for an abort, glibc's own message (``__abort_msg``);
- every thread, grouped by stack, each group classified by what it waits in;
- for each thread blocked on a mutex, the mutex (the futex word in ``rdi`` of the blocked
  syscall) and its owner (``__owner``), joined into a wait-for graph: cycles are deadlocks,
  a thread that owns the mutex it waits for is a self deadlock (a signal handler on top of
  the holder when a signal frame sits between), and an owner that is not in the process
  exited while holding it, or was a thread of the parent when ``fork()`` copied the lock;
- the code of our own modules (those with debug info, outside the system library
  directories): who loads, stores, frees, locks or calls what, read from the disassembly, so
  the report can say "``ResetRing`` frees ``g_ring`` and never clears it" with a file:line.

``triage()`` returns the report as Markdown.
"""

from __future__ import annotations

import json
import os
import re
import struct

import gdb  # type: ignore  # noqa: F401  (only importable inside gdb)

MAX_FRAMES = 40
MAX_SHOWN_FRAMES = 12
MAX_TEXT_BYTES = 16 * 1024 * 1024
SYSTEM_DIRS = ("/lib/", "/lib64/", "/usr/lib/", "/usr/lib64/", "/usr/libexec/")

SIGNALS = {4: "SIGILL", 5: "SIGTRAP", 6: "SIGABRT", 7: "SIGBUS", 8: "SIGFPE", 9: "SIGKILL",
           11: "SIGSEGV", 13: "SIGPIPE", 15: "SIGTERM", 3: "SIGQUIT", 31: "SIGSYS"}

# What a thread is doing, from the names of its top frames (libc exports these names, so they
# are there without libc's debug info).
WAITS = [
    ("mutex", ("pthread_mutex_lock", "__pthread_mutex_lock", "___pthread_mutex_lock",
               "__lll_lock_wait", "pthread_mutex_timedlock", "pthread_mutex_clocklock")),
    ("rwlock", ("pthread_rwlock_rdlock", "pthread_rwlock_wrlock", "__pthread_rwlock_rdlock",
                "__pthread_rwlock_wrlock")),
    ("condvar", ("pthread_cond_wait", "pthread_cond_timedwait", "pthread_cond_clockwait",
                 "__pthread_cond_wait", "std::condition_variable::wait")),
    ("semaphore", ("sem_wait", "sem_timedwait", "sem_clockwait", "__new_sem_wait")),
    ("join", ("pthread_join", "__pthread_clockjoin_ex", "std::thread::join")),
    ("sleep", ("clock_nanosleep", "__clock_nanosleep", "nanosleep", "__nanosleep", "usleep",
               "sleep", "__GI___clock_nanosleep")),
    ("io", ("read", "__read", "__libc_read", "recv", "recvfrom", "recvmsg", "poll", "__poll",
            "ppoll", "epoll_wait", "epoll_pwait", "select", "pselect", "accept", "accept4",
            "__libc_recv", "__libc_accept", "write", "__libc_write", "waitpid", "__waitpid",
            "wait4", "__wait4", "pause", "sigwait", "sigtimedwait", "sigwaitinfo")),
]
WAIT_WORDS = {
    "mutex": "waiting for a mutex", "rwlock": "waiting for a read-write lock",
    "condvar": "waiting on a condition variable", "semaphore": "waiting on a semaphore",
    "join": "waiting for another thread to exit", "sleep": "sleeping",
    "io": "blocked in a system call (I/O or wait)",
}
ABORT_FUNCS = ("abort", "raise", "pthread_kill", "__pthread_kill_implementation",
               "__pthread_kill_internal", "__GI_raise", "__GI_abort", "__libc_message",
               "__libc_message_impl", "__fortify_fail", "__chk_fail", "malloc_printerr",
               "__assert_fail", "__assert_fail_base", "__stack_chk_fail")
LOCK_CALLS = ("pthread_mutex_lock", "pthread_mutex_trylock", "pthread_mutex_timedlock",
              "pthread_rwlock_wrlock", "pthread_rwlock_rdlock", "pthread_spin_lock")
UNLOCK_CALLS = ("pthread_mutex_unlock", "pthread_rwlock_unlock", "pthread_spin_unlock")
FREE_CALLS = ("free", "operator delete", "_ZdlPv", "_ZdlPvm", "_ZdaPv", "cfree", "munmap",
              "dlclose")


# --------------------------------------------------------------------------- small helpers

def _ex(command):
    try:
        return gdb.execute(command, to_string=True)
    except gdb.error:
        return ""


def _hex(value):
    return "0x%x" % value


def _read(addr, size):
    try:
        return bytes(gdb.selected_inferior().read_memory(addr, size))
    except (gdb.MemoryError, gdb.error, OverflowError, ValueError):
        return None


def _qword(addr):
    data = _read(addr, 8)
    return struct.unpack("<Q", data)[0] if data else None


def _dword(addr):
    data = _read(addr, 4)
    return struct.unpack("<i", data)[0] if data else None


def _cstring(addr, limit=200):
    data = _read(addr, limit)
    if data is None:
        return None
    end = data.find(b"\0")
    return data[: end if end >= 0 else limit].decode("utf-8", "replace")


def _mapped(addr):
    return _read(addr, 1) is not None


def _base(path):
    return os.path.basename(path) if path else "?"


def _sym(addr):
    """``name+off`` for an address, from gdb's symbol lookup, or None."""
    text = _ex("info symbol 0x%x" % addr).strip()
    if not text or text.startswith("No symbol"):
        return None
    m = re.match(r"(.+?)(?: \+ (\d+))? in (?:section|load)", text)
    if not m:
        return None
    name = m.group(1)
    if m.group(2):
        return "%s+%s" % (name, m.group(2))
    return name


def _describe(addr):
    """``g_timers[1].fn`` for an address inside a global, using its debug type when there is one."""
    text = _ex("info symbol 0x%x" % addr)
    m = re.match(r"(.+?)(?: \+ (\d+))? in ", text)
    if not m:
        return _hex(addr)
    name, off = m.group(1), int(m.group(2) or 0)
    plain = _demangle(name)
    try:
        value = gdb.parse_and_eval("&'%s'" % name if not name.startswith("_Z") else "&%s" % plain)
        t = value.dereference().type.strip_typedefs()
    except gdb.error:
        return "%s+%d" % (plain, off) if off else plain
    out = plain
    while t.code in (gdb.TYPE_CODE_ARRAY, gdb.TYPE_CODE_STRUCT):
        if t.code == gdb.TYPE_CODE_ARRAY:
            el = t.target().strip_typedefs()
            if not el.sizeof:
                break
            out += "[%d]" % (off // el.sizeof)
            off %= el.sizeof
            t = el
        elif t.code == gdb.TYPE_CODE_STRUCT:
            hit = None
            for fld in t.fields():
                if not hasattr(fld, "bitpos"):
                    continue
                start = fld.bitpos // 8
                if start <= off < start + fld.type.strip_typedefs().sizeof:
                    hit = fld
            if hit is None:
                break
            out += ".%s" % hit.name
            off -= hit.bitpos // 8
            t = hit.type.strip_typedefs()
        else:
            break
        if t.code not in (gdb.TYPE_CODE_ARRAY, gdb.TYPE_CODE_STRUCT):
            break
    return out + ("+%d" % off if off else "")


def _field_name(pointer_name, offset):
    try:
        t = gdb.parse_and_eval(pointer_name).type.strip_typedefs()
        if t.code != gdb.TYPE_CODE_PTR:
            return None
        st = t.target().strip_typedefs()
        for fld in st.fields():
            if hasattr(fld, "bitpos") and fld.bitpos // 8 == offset:
                return "%s->%s" % (pointer_name, fld.name)
    except gdb.error:
        return None
    return None


def _line(addr):
    try:
        sal = gdb.find_pc_line(addr)
    except gdb.error:
        return None
    if sal and sal.symtab and sal.line:
        return "%s:%d" % (_base(sal.symtab.filename), sal.line)
    return None


def _header_line(addr):
    try:
        sal = gdb.find_pc_line(addr)
    except gdb.error:
        return False
    return bool(sal and sal.symtab and sal.symtab.filename.startswith(("/usr/include", "/usr/lib/gcc")))


def _demangle(name):
    if not name or not name.startswith("_Z"):
        return name
    out = _ex("demangle -l c++ -- %s" % name).strip()
    return out or name


# --------------------------------------------------------------------------- modules and ELF

class Elf:
    """Just enough of an ELF file: sections, the function symbols and file bytes."""

    def __init__(self, path):
        self.path = path
        self.sections = {}
        self.functions = []  # (value, size, name)
        self.objects = []
        with open(path, "rb") as f:
            self.data = f.read()
        d = self.data
        if d[:4] != b"\x7fELF" or d[4] != 2:
            raise ValueError("not a 64-bit ELF file")
        shoff, = struct.unpack_from("<Q", d, 0x28)
        shentsize, shnum, shstrndx = struct.unpack_from("<HHH", d, 0x3A)
        heads = []
        for i in range(shnum):
            heads.append(struct.unpack_from("<IIQQQQIIQQ", d, shoff + i * shentsize))
        strtab = heads[shstrndx]
        for h in heads:
            name = self._str(strtab[4], h[0])
            self.sections[name] = h
        for table, strings in ((".symtab", ".strtab"), (".dynsym", ".dynstr")):
            if table not in self.sections or self.functions and table == ".dynsym":
                continue
            sh = self.sections[table]
            st = self.sections[strings]
            for off in range(sh[4], sh[4] + sh[5], 24):
                st_name, st_info, _o, st_shndx, st_value, st_size = struct.unpack_from("<IBBHQQ", d, off)
                kind = st_info & 0xF
                if st_shndx == 0 or not st_value:
                    continue
                name = self._str(st[4], st_name)
                if kind == 2:
                    self.functions.append((st_value, st_size, name))
                elif kind == 1:
                    self.objects.append((st_value, st_size, name))
        self.functions.sort()

    def _str(self, offset, index):
        end = self.data.index(b"\0", offset + index)
        return self.data[offset + index:end].decode("utf-8", "replace")

    def section_range(self, name):
        h = self.sections.get(name)
        return (h[3], h[3] + h[5]) if h and h[3] else None

    def file_bytes(self, vaddr, size):
        for h in self.sections.values():
            if h[1] != 8 and h[3] and h[3] <= vaddr < h[3] + h[5]:
                off = h[4] + (vaddr - h[3])
                return self.data[off:off + size]
        return None


class Module:
    def __init__(self, path, text_lo, text_hi, has_debug):
        self.path = path
        self.name = _base(path)
        self.text = (text_lo, text_hi)
        self.has_debug = has_debug
        self.system = any(d in path for d in SYSTEM_DIRS) or self.name.startswith(
            ("libc.so", "libstdc++", "libgcc_s", "libm.so", "ld-linux", "libpthread", "libdl"))
        self.elf = None
        self.bias = 0
        try:
            self.elf = Elf(path)
            sec = self.elf.section_range(".text")
            if sec:
                self.bias = text_lo - sec[0]
            self.has_debug = ".debug_info" in self.elf.sections or _separate_debug(path)
        except (OSError, ValueError, IndexError, struct.error):
            self.elf = None
        self.ours = self.has_debug and not self.system

    def contains(self, addr):
        return self.text[0] <= addr < self.text[1]

    def in_image(self, addr):
        if not self.elf:
            return self.contains(addr)
        for h in self.elf.sections.values():
            if h[3] and h[3] + self.bias <= addr < h[3] + self.bias + h[5]:
                return True
        return False

    def range(self, section):
        if not self.elf:
            return None
        r = self.elf.section_range(section)
        return (r[0] + self.bias, r[1] + self.bias) if r else None

    @property
    def kind(self):
        if self.ours:
            return "yours"
        if self.system:
            return "system"
        return "another vendor's (no debug info)"


def load_modules():
    modules = []
    exe = gdb.current_progspace().filename
    files = _ex("info files")
    if exe:
        m = re.search(r"\s(0x[0-9a-f]+) - (0x[0-9a-f]+) is \.text\n", files)
        if m:
            modules.append(Module(exe, int(m.group(1), 16), int(m.group(2), 16), _has_debug(exe)))
    for line in _ex("info sharedlibrary").splitlines():
        m = re.match(r"\s*(0x[0-9a-f]+)\s+(0x[0-9a-f]+)\s+(Yes|No)\s*(\(\*\))?\s+(\S.*)$", line)
        if m:
            path = m.group(5).strip()
            modules.append(Module(path, int(m.group(1), 16), int(m.group(2), 16),
                                  m.group(4) is None and m.group(3) == "Yes"))
    return modules


def _separate_debug(path):
    for objfile in gdb.objfiles():
        owner = getattr(objfile, "owner", None)
        if owner is not None and owner.filename == path:
            return True
    return False


def _has_debug(path):
    for objfile in gdb.objfiles():
        if objfile.filename == path or (objfile.owner and objfile.owner.filename == path):
            if objfile.filename.endswith(".debug") or ".build-id" in objfile.filename:
                return True
    try:
        sym = gdb.lookup_global_symbol("main")
        return bool(sym and sym.symtab and sym.symtab.objfile.filename == path)
    except gdb.error:
        return False


def module_for(modules, addr):
    for mod in modules:
        if mod.contains(addr):
            return mod
    return None


# --------------------------------------------------------------------------- code reading

# Symbol names in <...> can hold their own angle brackets (C++ templates), so a name ends
# at the ">:" before the tab, or at the end of the operand text.
INSN = re.compile(r"^\s*(?:=>\s*)?0x([0-9a-f]+)(?:\s+<.*?>)?:\t\s*(.*)$")
TARGET = re.compile(r"0x([0-9a-f]+)(?:\s+<(.*)>)?\s*$")
COMMENT = re.compile(r"#\s*0x([0-9a-f]+)(?:\s+<(.*)>)?\s*$")


class Insn:
    __slots__ = ("addr", "mnem", "ops", "ref", "refsym", "target", "targetsym", "next")

    def __init__(self, addr, text, nxt):
        self.addr = addr
        self.next = nxt
        text = text.split("\t")[-1] if "\t" in text else text
        parts = text.strip().split(None, 1)
        self.mnem = parts[0] if parts else ""
        if self.mnem in ("rep", "repz", "repnz", "lock", "notrack", "bnd") and len(parts) > 1:
            more = parts[1].split(None, 1)
            self.mnem = more[0]
            parts = [self.mnem] + more[1:]
        self.ops = parts[1] if len(parts) > 1 else ""
        self.ref = self.refsym = self.target = self.targetsym = None
        c = COMMENT.search(self.ops)
        if c:
            self.ref = int(c.group(1), 16)
            self.refsym = c.group(2)
            self.ops = self.ops[:c.start()].rstrip()
        if self.mnem.startswith(("j", "call")):
            t = TARGET.match(self.ops.strip())
            if t:
                self.target = int(t.group(1), 16)
                self.targetsym = t.group(2)

    def callee(self):
        if self.mnem.startswith("call") or (self.mnem == "jmp" and self.targetsym and "@plt" in self.targetsym):
            name = self.targetsym or ""
            name = re.sub(r"@plt$", "", name)
            name = re.sub(r"\+\d+$", "", name)
            return _demangle(name)
        return None

    def stores_ref(self):
        """True when the rip-relative memory operand is the destination."""
        if self.ref is None or "[rip" not in self.ops:
            return False
        dest = self.ops.split(",", 1)[0]
        return "[rip" in dest and self.mnem not in ("cmp", "test", "push", "lea") and not self.mnem.startswith("j")

    def sets(self, reg):
        dest = self.ops.split(",", 1)[0].strip()
        return dest == reg and self.mnem in ("mov", "lea", "movzx", "movsx", "movsxd", "xor", "pop")


class Code:
    """The disassembly of our modules, read once, and what refers to what."""

    def __init__(self, modules):
        self.modules = [m for m in modules if m.ours and m.elf]
        self.functions = []  # (start, end, name, module)
        self.insns = {}      # function start -> [Insn]
        for mod in self.modules:
            for value, size, name in mod.elf.functions:
                if size:
                    self.functions.append((value + mod.bias, value + mod.bias + size, _demangle(name), mod))
        self.functions.sort()
        self._all = None

    def function_at(self, addr):
        for start, end, name, mod in self.functions:
            if start <= addr < end:
                return start, end, name, mod
        return None

    def function_named(self, name):
        for f in self.functions:
            if f[2] == name or f[2].split("(")[0] == name:
                return f
        return None

    def disassemble(self, start):
        if start in self.insns:
            return self.insns[start]
        f = self.function_at(start)
        out = []
        if f:
            text = _ex("disassemble 0x%x,0x%x" % (f[0], f[1]))
            rows = []
            for line in text.splitlines():
                m = INSN.match(line)
                if m:
                    rows.append((int(m.group(1), 16), m.group(2)))
            for i, (addr, body) in enumerate(rows):
                nxt = rows[i + 1][0] if i + 1 < len(rows) else f[1]
                out.append(Insn(addr, body, nxt))
        self.insns[start] = out
        return out

    def all_functions(self):
        if self._all is None:
            total = 0
            self._all = []
            for f in self.functions:
                total += f[1] - f[0]
                if total > MAX_TEXT_BYTES:
                    break
                self._all.append(f)
        return self._all

    def references(self, addr, size=8):
        """Instructions in our code whose rip-relative operand falls in [addr, addr+size)."""
        hits = []
        for f in self.all_functions():
            for insn in self.disassemble(f[0]):
                if insn.ref is not None and addr <= insn.ref < addr + max(size, 1):
                    hits.append((f, insn))
        return hits

    def calls_to(self, name_or_addr):
        hits = []
        for f in self.all_functions():
            for insn in self.disassemble(f[0]):
                callee = insn.callee()
                if callee is None and insn.mnem == "jmp" and insn.target is not None:
                    tf = self.function_at(insn.target)
                    if tf and tf[0] == insn.target and tf[0] != f[0]:
                        callee = tf[2]
                if callee is None:
                    continue
                if isinstance(name_or_addr, int):
                    if insn.target == name_or_addr:
                        hits.append((f, insn))
                elif callee == name_or_addr or callee.split("(")[0] == name_or_addr:
                    hits.append((f, insn))
        return hits

    def calls_in(self, fstart):
        out = []
        for i in self.disassemble(fstart):
            if i.callee():
                out.append(i)
            elif i.mnem == "jmp" and i.target is not None:
                tf = self.function_at(i.target)
                if tf and tf[0] == i.target and tf[0] != fstart:
                    i.targetsym = i.targetsym or tf[2]
                    out.append(i)
        return out


def _short(name):
    """A function name without its parameter list; a lambda run by std::thread is named after
    the function that holds the lambda."""
    m = re.search(r"([\w:~]+)\([^()]*\)::\{lambda", name)
    if m:
        return "lambda in %s" % m.group(1)
    if name.endswith(")"):
        depth = 0
        for i in range(len(name) - 1, -1, -1):
            depth += {")": 1, "(": -1}.get(name[i], 0)
            if depth == 0:
                return name[:i]
    return name


def _where(f, insn=None):
    name = _short(f[2])
    line = _line(insn.addr) if insn is not None else _line(f[0])
    if line and _header_line(insn.addr if insn is not None else f[0]):
        line = None
        for addr in range(insn.addr if insn is not None else f[0], f[1], 1):
            sal = gdb.find_pc_line(addr)
            if sal and sal.symtab and sal.line and not sal.symtab.filename.startswith(("/usr/include", "/usr/lib/gcc")):
                line = "%s:%d" % (_base(sal.symtab.filename), sal.line)
                break
    return "`%s` (%s)" % (name, line) if line else "`%s`" % name


def _arg_source(code, call_insn, fstart, reg="rdi"):
    """The instruction that last set ``reg`` before a call, within the same straight run."""
    insns = code.disassemble(fstart)
    idx = next((i for i, x in enumerate(insns) if x.addr == call_insn.addr), None)
    if idx is None:
        return None
    for back in range(idx - 1, max(-1, idx - 12), -1):
        insn = insns[back]
        if insn.mnem.startswith(("call", "ret")) or insn.mnem == "jmp":
            return None
        if insn.sets(reg):
            return insn
    return None


def _call_arg_global(code, f, call_insn, reg="rdi"):
    """The global a call's argument comes from: ``lea rdi,[rip+X]`` (address of X), ``mov rdi,
    [rip+X]`` (value of X), or a register that was loaded from X a few instructions earlier."""
    src = _arg_source(code, call_insn, f[0], reg)
    if src is None:
        return None
    if src.ref is not None:
        return (src.ref, src.refsym, "lea" if src.mnem == "lea" else "value")
    m = re.match(r"\w+,\s*(?:QWORD PTR )?\[?(\w+)(?:\+0x[0-9a-f]+)?\]?$", src.ops)
    if m and m.group(1) != reg:
        inner = _arg_source(code, src, f[0], m.group(1))
        if inner is not None and inner.ref is not None:
            kind = "field" if "[" in src.ops else ("lea" if inner.mnem == "lea" else "value")
            return (inner.ref, inner.refsym, kind)
    return None


def _cfg_paths_to_exit(insns, start_idx, stop):
    """Indexes of exits (ret, tail jump out) reachable from start_idx without passing an
    instruction for which stop(insn) is true. Returns (exit insn, the last branch before it)."""
    by_addr = {x.addr: i for i, x in enumerate(insns)}
    seen = set()
    todo = [(start_idx, None)]
    exits = []
    while todo:
        i, branch = todo.pop()
        while i is not None and i < len(insns) and i not in seen:
            seen.add(i)
            insn = insns[i]
            if stop(insn):
                break
            if insn.mnem.startswith("ret"):
                exits.append((insn, branch))
                break
            if insn.mnem == "jmp":
                j = by_addr.get(insn.target) if insn.target else None
                if j is None:
                    exits.append((insn, branch))
                    break
                i = j
                continue
            if insn.mnem.startswith("j") and insn.target:
                j = by_addr.get(insn.target)
                if j is not None:
                    todo.append((j, insn))
            if insn.callee() in ("abort", "exit", "_exit", "__stack_chk_fail", "__assert_fail",
                                 "std::terminate", "__cxa_throw", "pthread_exit"):
                break
            i += 1
    return exits


# --------------------------------------------------------------------------- threads

class Frame:
    def __init__(self, f, modules):
        self.pc = f.pc()
        self.kind = f.type()
        try:
            self.name = f.name()
        except gdb.error:
            self.name = None
        if self.name:
            self.name = _demangle(self.name)
        self.module = module_for(modules, self.pc)
        self.line = None
        self.path = None
        self.header = False
        self.inline = self.kind == gdb.INLINE_FRAME
        self.sigtramp = self.kind == gdb.SIGTRAMP_FRAME
        if self.module and self.module.ours:
            try:
                sal = f.find_sal()
                if sal and sal.symtab and sal.line:
                    self.line = "%s:%d" % (_base(sal.symtab.filename), sal.line)
                    try:
                        self.path = "%s:%d" % (sal.symtab.fullname(), sal.line)
                    except (gdb.error, AttributeError):
                        self.path = "%s:%d" % (sal.symtab.filename, sal.line)
                    self.header = sal.symtab.filename.startswith(("/usr/include", "/usr/lib/gcc"))
            except gdb.error:
                pass
        self.regs = {}
        for reg in ("rip", "rsp", "rbp", "rbx", "r12", "r13", "r14", "r15", "rdi", "rsi", "rax",
                    "rdx", "rcx", "orig_rax"):
            try:
                self.regs[reg] = int(f.read_register(reg)) & 0xFFFFFFFFFFFFFFFF
            except (gdb.error, ValueError):
                pass
        self.frame = f

    @property
    def ours(self):
        return bool(self.module and self.module.ours)

    def label(self):
        if self.sigtramp:
            return "<signal handler called>"
        name = self.name or "??"
        if name.startswith("std::") and "lambda" in name:
            name = "lambda"
        base = name.split("(")[0] if "(" in name and not name.startswith("operator") else name
        if self.ours:
            return "%s%s" % (base, " (%s)" % self.line if self.line else "")
        if self.module:
            return "%s!%s" % (self.module.name, base) if self.name else "%s+0x%x" % (
                self.module.name, self.pc - self.module.text[0])
        return "?? (0x%x, no module)" % self.pc


class Thread:
    def __init__(self, num, lwp, frames):
        self.num = num
        self.lwp = lwp
        self.frames = frames
        self.state = self._classify()
        self.waits_on = None   # mutex address
        self.note = None

    def _classify(self):
        for f in self.frames[:8]:
            if f.ours:
                break
            name = (f.name or "").split("(")[0]
            for state, names in WAITS:
                if name in names or any(name.startswith(n + "@") for n in names) or name.endswith(names):
                    return state
        if self.frames and self.frames[0].ours:
            return "running"
        return "other"

    def first_ours(self):
        for f in self.frames:
            if f.ours and not f.header:
                return f
        for f in self.frames:
            if f.ours and not f.inline:
                return f
        for f in self.frames:
            if f.ours:
                return f
        return None

    def key(self):
        names = []
        for f in self.frames:
            if f.ours or (f.name and not f.module) or f.sigtramp:
                names.append(f.label().split(" (")[0])
            elif f.name:
                names.append(f.name.split("(")[0])
            else:
                names.append(f.module.name if f.module else "??")
        return (self.state, tuple(names[:12]))


def load_threads(modules):
    inferior = gdb.selected_inferior()
    current = gdb.selected_thread()
    threads = []
    for th in sorted(inferior.threads(), key=lambda t: t.num):
        th.switch()
        frames = []
        try:
            f = gdb.newest_frame()
            while f is not None and len(frames) < MAX_FRAMES:
                frames.append(Frame(f, modules))
                f = f.older()
        except gdb.error:
            pass
        threads.append(Thread(th.num, th.ptid[1], frames))
    if current is not None:
        current.switch()
    return threads


# --------------------------------------------------------------------------- the triage

class Report:
    def __init__(self):
        self.causes = []
        self.notes = []
        self.next = []

    def cause(self, text):
        if text not in self.causes:
            self.causes.append(text)

    def note(self, text):
        if text not in self.notes:
            self.notes.append(text)


def _signal_info():
    try:
        si = gdb.parse_and_eval("$_siginfo")
        signo = int(si["si_signo"])
        code = int(si["si_code"])
        addr = None
        if signo in (4, 7, 8, 11):
            addr = int(si["_sifields"]["_sigfault"]["si_addr"]) & 0xFFFFFFFFFFFFFFFF
        return signo, code, addr
    except (gdb.error, RuntimeError):
        return None, None, None


def _abort_message():
    try:
        p = int(gdb.parse_and_eval("(unsigned long)*(void**)&__abort_msg"))
    except gdb.error:
        return None
    if not p:
        return None
    text = _cstring(p + 4, 400)
    return text.strip() if text else None


def _heap_chunk(ptr):
    """(size, flags, sane) of the malloc chunk a user pointer belongs to."""
    raw = _qword(ptr - 8)
    if raw is None:
        return None
    size = raw & ~7
    flags = raw & 7
    sane = 32 <= size <= (1 << 31) and size % 16 == 0 and not (flags & 4 and False)
    if sane and not (flags & 2):
        nxt = _qword(ptr - 8 + size)
        if nxt is None or (nxt & ~7) < 16:
            sane = False
    return size, flags, sane


def _freed_chunk(ptr):
    """True when the block looks like it sits in a tcache or fastbin list: its first word is a
    safe-linked next pointer (PROTECT_PTR: (pos >> 12) ^ next)."""
    first = _qword(ptr)
    if first is None:
        return False
    decoded = first ^ (ptr >> 12)
    if decoded == 0:
        return True
    return decoded % 16 == 0 and abs(decoded - ptr) < (64 << 20)


def _printable(b):
    return 0x20 <= b < 0x7F


class Triage:
    def __init__(self, ours_hint=None):
        gdb.execute("set pagination off", to_string=True)
        gdb.execute("set print pretty off", to_string=True)
        gdb.execute("set disassembly-flavor intel", to_string=True)
        gdb.execute("set print asm-demangle on", to_string=True)
        self.modules = load_modules()
        if ours_hint:
            for m in self.modules:
                if m.name in ours_hint:
                    m.ours = True
        self.code = Code(self.modules)
        self.event = gdb.selected_thread()
        self.threads = load_threads(self.modules)
        self.by_lwp = {t.lwp: t for t in self.threads}
        self.event_thread = next((t for t in self.threads if self.event and t.num == self.event.num), None)
        self.signo, self.sicode, self.addr = _signal_info()
        self.abort_msg = _abort_message() if self.signo == 6 else None
        self.report = Report()
        self.pid = gdb.selected_inferior().pid
        self.flagged = {}  # thread num -> why it matters
        self.memory = None  # what the crash map draws as memory (see picture)
        self.cycle = []    # lock cycle: (thread, [(mutex, frame that took it)], mutex it waits for)

    # ---------------------------------------------------------------- analyses

    def run(self):
        self.locks()
        self.busy_threads()
        if self.signo == 6:
            self.aborted()
        elif self.signo in (7, 11, 4, 8):
            self.faulted()
        elif self.signo is not None and self.event_thread and self.event_thread.state != "running":
            self.report.note("The process was stopped by %s; see the threads below."
                             % SIGNALS.get(self.signo, "signal %d" % self.signo))
        return self.render()

    # ----- locks

    def locks(self):
        owners = {}
        for t in self.threads:
            if t.state != "mutex" or not t.frames:
                continue
            f0 = t.frames[0]
            futex = f0.regs.get("rdi")
            if f0.regs.get("orig_rax") not in (202,) or futex is None:
                futex = self._mutex_from_frames(t)
            if futex is None:
                continue
            owner = _dword(futex + 8)
            t.waits_on = futex
            owners[futex] = owner
        if not owners:
            return
        waiting = {t.lwp: t.waits_on for t in self.threads if t.waits_on}
        reported = set()
        # Self deadlock and orphaned owners.
        for mutex, owner in owners.items():
            name = self._name(mutex)
            waiters = [t for t in self.threads if t.waits_on == mutex]
            if owner in self.by_lwp and self.by_lwp[owner].waits_on == mutex:
                self._self_deadlock(self.by_lwp[owner], mutex, name)
                reported.add(mutex)
            elif owner and owner not in self.by_lwp:
                self._orphaned(mutex, name, owner, waiters)
                reported.add(mutex)
        # Cycles.
        seen_cycles = set()
        for t in self.threads:
            path = []
            cur = t
            while cur and cur.waits_on and cur.lwp not in path:
                path.append(cur.lwp)
                owner = owners.get(cur.waits_on)
                cur = self.by_lwp.get(owner)
            if cur and cur.lwp in path:
                cycle = path[path.index(cur.lwp):]
                key = frozenset(cycle)
                if len(cycle) > 1 and key not in seen_cycles:
                    seen_cycles.add(key)
                    self._deadlock([self.by_lwp[l] for l in cycle], owners)
        # Plain contention: owner is alive and not waiting on a mutex.
        for mutex, owner in owners.items():
            if mutex in reported or owner not in self.by_lwp:
                continue
            holder = self.by_lwp[owner]
            if holder.waits_on:
                continue
            waiters = [t for t in self.threads if t.waits_on == mutex]
            self.flagged.setdefault(holder.num, "holds %s, which %s wait for" % (
                self._name(mutex), _count(len(waiters), "thread")))
            for w in waiters:
                self.flagged.setdefault(w.num, "waits for %s, held by thread %d (%s)" % (
                    self._name(mutex), holder.num, holder.state))

    def _mutex_from_frames(self, t):
        for f in t.frames[:6]:
            if f.name and "mutex_lock" in f.name and "rdi" in f.regs:
                return f.regs["rdi"]
        return None

    def _name(self, addr):
        sym = _sym(addr)
        if sym:
            return "`%s`" % _demangle(sym)
        return "the mutex at %s" % _hex(addr)

    def _holder_frame(self, t, mutex):
        """Our frame in t that took the mutex: the function that locks it in our code and is
        on the stack."""
        lockers = {f[0] for f, _ in self._lock_sites(mutex)}
        for fr in t.frames:
            if fr.ours:
                fn = self.code.function_at(fr.pc)
                if fn and fn[0] in lockers:
                    return fr
        return t.first_ours()

    def _lock_sites(self, mutex):
        sites = []
        for f, insn in self.code.calls_to("pthread_mutex_lock") + self.code.calls_to("pthread_mutex_trylock"):
            arg = _call_arg_global(self.code, f, insn)
            if arg and arg[0] == mutex:
                sites.append((f, insn))
        return sites

    def _deadlock(self, cycle, owners):
        parts = []
        for t in cycle:
            holds = [m for m, o in owners.items() if o == t.lwp]
            waits = self._name(t.waits_on)
            where = self._lock_frame(t)
            held = ", ".join(self._name(m) for m in holds) or "a lock"
            parts.append("thread %d holds %s and waits for %s in %s" % (t.num, held, waits, where))
            self.cycle.append((t, [(m, _not_header(t, self._holder_frame(t, m))) for m in holds], t.waits_on))
            self.flagged[t.num] = "deadlock: holds %s, waits for %s" % (held, waits)
        self.report.cause("**Deadlock:** " + "; ".join(parts) + ". The locks are taken in opposite "
                          "orders: take them in one fixed order everywhere.")
        for t in cycle:
            for w in self.threads:
                if w.waits_on and w not in cycle and owners.get(w.waits_on) == t.lwp:
                    self.flagged.setdefault(w.num, "waits for %s, held by deadlocked thread %d"
                                            % (self._name(w.waits_on), t.num))

    def lock_line(self, mutex, fr):
        """file:line where fr's function locks mutex, from the code. An inlined
        std::mutex::lock sits on header lines, so the line of ours is found between the
        lines around it, as the one that names the mutex."""
        fn = self.code.function_at(fr.pc) if fr is not None else None
        name = self._name(mutex).strip("`")
        for f, insn in self._lock_sites(mutex) if fn else ():
            if f[0] != fn[0]:
                continue
            lines = []
            for addr in (insn.addr, f[0]):
                sal = gdb.find_pc_line(addr)
                if sal and sal.symtab and sal.line and \
                        not sal.symtab.filename.startswith(("/usr/include", "/usr/lib/gcc")):
                    lines.append((sal.symtab.fullname(), sal.line))
            for addr in range(insn.addr, f[1]):
                sal = gdb.find_pc_line(addr)
                if sal and sal.symtab and sal.line and \
                        not sal.symtab.filename.startswith(("/usr/include", "/usr/lib/gcc")):
                    lines.append((sal.symtab.fullname(), sal.line))
                    break
            if not lines:
                continue
            path = lines[0][0]
            lo, hi = min(n for p, n in lines if p == path), max(n for p, n in lines if p == path)
            if lo == hi:
                return "%s:%d" % (path, lo)
            try:
                with open(path, encoding="utf-8", errors="replace") as src:
                    text = src.read().splitlines()
            except OSError:
                return None
            short = name.split("::")[-1]
            for n in range(hi, lo - 1, -1):
                if 0 < n <= len(text) and re.search(r"\b%s\b" % re.escape(short), text[n - 1]):
                    return "%s:%d" % (path, n)
            return None
        return None

    def _lock_frame(self, t):
        f = t.first_ours()
        if f:
            return "`%s`" % f.label()
        return "thread %d" % t.num

    def _self_deadlock(self, t, mutex, name):
        frames = t.frames
        sig = next((i for i, f in enumerate(frames) if f.sigtramp), None)
        if sig is not None:
            handler = [f for f in frames[:sig] if f.ours and not f.header]
            interrupted = [f for f in frames[sig + 1:] if f.ours and not f.header]
            inner = handler[0].label() if handler else "?"
            i = interrupted[0].label() if interrupted else "?"
            installed = self._signal_handlers()
            entry = handler[-1].label().split(" (")[0] if handler else None
            hname = None
            for hf, where in installed:
                if entry and (hf[2].split("(")[0] == entry or any(
                        c.callee() and c.callee().split("(")[0] == entry or
                        (c.mnem == "jmp" and self.code.function_at(c.target or 0) and
                         self.code.function_at(c.target)[2].split("(")[0] == entry)
                        for c in self.code.disassemble(hf[0]))):
                    hname = "`%s` (installed in %s)" % (hf[2].split("(")[0], where)
            self.report.cause(
                "**Self deadlock in a signal handler:** thread %d waits for %s, which it already "
                "holds. A signal arrived while `%s` held it, and the handler %s called `%s`, which "
                "takes the same lock again. Locks (and malloc, printf, ...) are not "
                "async-signal-safe: in the handler only set a flag (or write to a pipe) and do the "
                "work outside it." % (t.num, name, i, hname or "on top of it", inner))
        else:
            where = self._lock_frame(t)
            self.report.cause("**Self deadlock:** thread %d waits for %s, which it already holds, in "
                              "%s. The mutex is not recursive; the same thread locks it twice."
                              % (t.num, name, where))
        self.flagged[t.num] = "waits for %s, which it holds itself" % name

    def _signal_handlers(self):
        """Functions our code passes to sigaction()/signal(): (function, where installed)."""
        out = []
        for f, call in self.code.calls_to("sigaction") + self.code.calls_to("signal"):
            for insn in self.code.disassemble(f[0]):
                if insn.addr >= call.addr:
                    break
                if insn.mnem == "lea" and insn.ref is not None:
                    hf = self.code.function_at(insn.ref)
                    if hf and hf[0] == insn.ref:
                        out.append((hf, _where(f, call)))
        return out

    def _orphaned(self, mutex, name, owner, waiters):
        who = ("thread %d waits" % waiters[0].num) if len(waiters) == 1 else (
            "threads %s wait" % ", ".join(str(w.num) for w in waiters))
        lockers = self._lock_sites(mutex)
        lock_list = ", ".join(sorted({_where(f, i) for f, i in lockers})) or "no site found in your code"
        main_lwp = self.pid or min(self.by_lwp)
        if owner < main_lwp:
            forkers = self.code.calls_to("fork") + self.code.calls_to("vfork")
            fk = ", ".join(sorted({_where(f, i) for f, i in forkers}))
            self.report.cause(
                "**Lock copied by fork() while held:** %s for %s, owned by LWP %d, "
                "which is older than this process (PID %d) and is not in it. The lock was held by "
                "another thread of the parent when %s called fork(); the child has only the forking "
                "thread, so nobody will release it. Code that takes %s: %s. Fix: in the child call "
                "only async-signal-safe functions until exec(), or do not fork while other threads "
                "may hold locks (pthread_atfork can take and release them around the fork)."
                % (who, name, owner, main_lwp, fk or "your code", name, lock_list))
        else:
            leaks = []
            for f, insn in lockers:
                insns = self.code.disassemble(f[0])
                idx = next((k for k, x in enumerate(insns) if x.addr == insn.addr), None)
                if idx is None:
                    continue
                exits = _cfg_paths_to_exit(insns, idx + 1, lambda x: x.callee() in UNLOCK_CALLS)
                for ex, branch in exits:
                    at = _line(branch.addr) if branch else _line(ex.addr)
                    leaks.append("`%s` can return without unlocking it (the path through %s)"
                                 % (f[2].split("(")[0], at or _hex(ex.addr)))
            leak_text = ("; ".join(sorted(set(leaks))) + ". ") if leaks else ""
            self.report.cause(
                "**Lock owner is gone:** %s for %s, owned by LWP %d, which no longer "
                "exists: that thread exited (or was cancelled) while holding it. %sCode that takes "
                "it: %s." % (who, name, owner, leak_text, lock_list))
        for w in waiters:
            self.flagged[w.num] = "waits for %s, owned by LWP %d that no longer exists" % (name, owner)

    # ----- busy threads

    def busy_threads(self):
        for t in self.threads:
            if t is self.event_thread and self.signo in (7, 11, 4, 8):
                continue
            if not t.frames or not t.frames[0].ours or t.frames[0].inline:
                continue
            fr = t.frames[0]
            fn = self.code.function_at(fr.pc)
            if not fn:
                continue
            insns = self.code.disassemble(fn[0])
            loop = None
            for insn in insns:
                if insn.mnem.startswith("j") and insn.target and insn.target <= fr.pc <= insn.addr:
                    if insn.addr - insn.target < 256:
                        loop = (insn.target, insn.next)
            if not loop:
                continue
            body = [x for x in insns if loop[0] <= x.addr < loop[1]]
            if any(x.callee() for x in body):
                continue
            reads = {(x.ref, x.refsym) for x in body if x.ref is not None and not x.stores_ref()
                     and x.mnem != "lea"}
            stores = [x for x in body if x.stores_ref()]
            if not reads or stores:
                continue
            for ref, sym in sorted(reads):
                gname = _demangle(sym) if sym else _hex(ref)
                value = _dword(ref)
                writers = [(f, i) for f, i in self.code.references(ref, 4) if i.stores_ref()]
                wtext = ", ".join(sorted({_where(f, i) for f, i in writers})) or "nothing in your code"
                skips = []
                for f, i in writers:
                    ins = self.code.disassemble(f[0])
                    exits = _cfg_paths_to_exit(ins, 0, lambda x, a=i.addr: x.addr == a)
                    for ex, branch in exits:
                        skips.append("`%s` can return without setting it (the path through %s)"
                                     % (f[2].split("(")[0], _line(branch.addr) if branch else _line(ex.addr)))
                skip_text = (" " + "; ".join(sorted(set(skips))) + ".") if skips else ""
                if skips:
                    skip_text += self._constant_args(writers)
                self.report.cause(
                    "**Busy wait that will not end:** thread %d spins in `%s` waiting for `%s` to "
                    "change (it is %s now), with no sleep or lock in the loop. Written by %s.%s"
                    % (t.num, fr.label(), gname, value, wtext, skip_text))
                self.flagged[t.num] = "spinning on `%s`" % gname

    def _constant_args(self, writers):
        """Calls to the given functions that pass a constant string, with that string: the input
        that takes the early-return path is often right there."""
        out = []
        for name in sorted({f[2].split("(")[0] for f, _ in writers}):
            for f, call in self.code.calls_to(name)[:4]:
                for reg in ("rdi", "rsi"):
                    src = _arg_source(self.code, call, f[0], reg)
                    if src is not None and src.mnem == "lea" and src.ref is not None:
                        text = _cstring(src.ref, 80)
                        if text:
                            out.append("%s calls `%s` with \"%s\"" % (_where(f, call), name, text))
                            break
        return (" " + "; ".join(out) + ".") if out else ""

    # ----- aborts

    def aborted(self):
        t = self.event_thread
        msg = self.abort_msg
        ours = t.first_ours() if t else None
        if msg and re.search(r"malloc|free|corrupt|double free|chunk|tcache|heap", msg):
            self.heap_corruption(t, msg)
            return
        if msg and "stack smashing" in msg:
            if ours:
                self.report.cause("**Stack buffer overrun:** `%s` wrote past a local array and "
                                  "broke its stack guard (\"%s\"). Check the writes into its local "
                                  "buffers." % (ours.label(), msg))
            return
        if msg and ("Assertion" in msg or "assert" in msg):
            self.report.cause("**Assertion failed:** %s (in %s)." % (msg, ours.label() if ours else "?"))
            return
        if msg and "buffer overflow detected" in msg:
            caller = ours.label() if ours else "?"
            self.report.cause("**Buffer overflow caught by _FORTIFY_SOURCE** in %s: a copy into a "
                              "buffer was larger than the buffer." % caller)
            return
        names = [f.name or "" for f in (t.frames if t else [])]
        if any("__cxa_throw" in n or "terminate" in n for n in names):
            self.cpp_terminate(t)
            return
        if ours:
            hang = self.report.causes
            text = "abort() was called on purpose by `%s`" % ours.label()
            if hang:
                self.report.note(text + ": this dump is a stop on request (a watchdog or a "
                                 "health check), and the cause is in the other threads, above.")
            else:
                self.report.note(text + ". If it is a watchdog, the stall is in the other threads.")
                self.report.next.append("thread apply all bt")

    def cpp_terminate(self, t):
        for f in t.frames:
            if f.name and "__cxa_throw" in f.name:
                tinfo = f.regs.get("rsi")
                obj = f.regs.get("rdi")
                tname = _sym(tinfo) if tinfo else None
                thrower = next((x for x in t.frames if x.ours), None)
                self.report.cause("**Uncaught C++ exception** %s thrown in %s and not caught: "
                                  "std::terminate ended the process." %
                                  ("of type `%s`" % _demangle(tname.replace("typeinfo for ", "")) if tname else "",
                                   "`%s`" % thrower.label() if thrower else "?"))
                return
        self.report.cause("**std::terminate** was called (an exception escaped a noexcept function "
                          "or a thread function).")

    def heap_corruption(self, t, msg):
        ours = t.first_ours() if t else None
        freeing = None
        for f in t.frames:
            if f.name in ("free", "__GI___libc_free", "__libc_free", "cfree", "realloc", "malloc",
                          "__libc_malloc", "_int_free", "_int_malloc", "calloc"):
                freeing = f.name
        ptr = self._freed_pointer(t, ours)
        head = "**Heap corruption detected by glibc** (\"%s\")" % msg
        where = " in `%s`" % ours.label() if ours else ""
        if ptr is None:
            self.report.cause(head + where + ". glibc checks a block only when it is freed or "
                              "reused, so the code that broke it ran earlier.")
            return
        chunk = _heap_chunk(ptr)
        raw = _read(ptr - 16, 16)
        detail = ""
        if raw is not None:
            size_field = struct.unpack("<Q", raw[8:16])[0]
            detail = " Its header's size field is %s%s." % (
                _hex(size_field), " (not a valid size)" if not (chunk and chunk[2]) else "")
        self.report.cause(head + where + ", which %s the block at %s.%s glibc checks a block only "
                          "when it is freed or reused, so the code that broke it ran earlier."
                          % ("frees" if "free" in (freeing or "free") else "allocates next to",
                             _hex(ptr), detail))
        self.overrun_text(ptr)

    def _freed_pointer(self, t, ours):
        if ours is None:
            return None
        fn = self.code.function_at(ours.pc)
        if not fn:
            return None
        insns = self.code.disassemble(fn[0])
        call = next((x for x in insns if x.next == ours.pc), None)
        if call is None:
            return None
        src = _arg_source(self.code, call, fn[0], "rdi")
        if src is None:
            return None
        return self._eval_operand(src, ours)

    def _eval_operand(self, insn, frame):
        """Value of the source operand of a mov/lea, using the frame's registers."""
        ops = insn.ops.split(",", 1)
        if len(ops) < 2:
            return None
        src = ops[1].strip()
        if insn.ref is not None:
            return insn.ref if insn.mnem == "lea" else _qword(insn.ref)
        m = re.match(r"(?:QWORD PTR )?\[(\w+)(?:([+-])0x([0-9a-f]+))?\]$", src)
        if m:
            base = frame.regs.get(m.group(1))
            if base is None or m.group(1) not in ("rbx", "rbp", "r12", "r13", "r14", "r15"):
                return None
            off = int(m.group(3), 16) if m.group(3) else 0
            addr = base + off if m.group(2) != "-" else base - off
            return addr if insn.mnem == "lea" else _qword(addr)
        if src in ("rbx", "rbp", "r12", "r13", "r14", "r15"):
            return frame.regs.get(src)
        return None

    def overrun_text(self, ptr):
        """Bytes written over a block's header: a readable text run that crosses it, where that
        text lives in our modules, and who uses it."""
        window = _read(ptr - 160, 168)
        if window is None:
            return
        header = 160 - 16
        if not any(_printable(b) for b in window[header:header + 16]):
            return
        start = header + 8
        while start > 0 and _printable(window[start - 1]):
            start -= 1
        end = start
        while end < len(window) and _printable(window[end]):
            end += 1
        if end <= header + 8:
            return
        text = window[start:end].decode("ascii", "replace")
        if len(text) < 8:
            return
        text_addr = ptr - 160 + start
        block = _heap_chunk(text_addr)
        cap = ""
        if block and block[2]:
            cap = " The block it starts in holds 0x%x bytes; the text is %d bytes with its NUL." % (
                block[0] - 8, len(text) + 1)
        source = self.find_text(text)
        users = ""
        if source:
            refs = self.code.references(source[0], 1)
            funcs = sorted({_where(f, i) for f, i in refs})
            calls = set()
            for f, i in refs:
                for c in self.code.calls_in(f[0]):
                    if c.addr > i.addr:
                        callee = c.callee() or _demangle(re.sub(r"\+\d+$", "", c.targetsym or ""))
                        calls.add(callee.split("(")[0])
                        break
            users = " It is the text of %s, used by %s%s." % (
                "`%s`" % source[1] if source[1] else _hex(source[0]), ", ".join(funcs) or "?",
                " (which passes it to %s)" % ", ".join("`%s`" % c for c in sorted(calls)) if calls else "")
        if block and block[2]:
            size_field = text_addr + block[0] - 8   # the next chunk's size word
            self.memory = {
                "kind": "overrun", "base": _hex(text_addr),
                "block": {"offset": 0, "size": block[0] - 8, "label": "the block the text starts in"},
                "header": {"offset": block[0] - 8, "size": 8, "address": _hex(size_field),
                           "label": "next block's size field", "damaged": True},
                "next": {"offset": block[0], "size": 32, "label": "next block"},
                "write": {"offset": 0, "size": len(text) + 1, "text": text[:80],
                          "evidence": "dump", "label": "the text of `%s`" % source[1] if source and source[1]
                          else "the text found in memory"},
            }
        self.report.cause(
            "**What overwrote it:** the text \"%s\" runs from %s over the block's header.%s%s Fix "
            "the copy so it stops at the size of the block it writes into." % (
                text[:80], _hex(text_addr), cap, users))

    def find_text(self, text):
        needle = text[:24].encode()
        for mod in self.modules:
            if not mod.ours:
                continue
            for sec in (".rodata", ".data"):
                r = mod.range(sec)
                if not r:
                    continue
                try:
                    hit = gdb.selected_inferior().search_memory(r[0], r[1] - r[0], needle)
                except gdb.error:
                    hit = None
                if hit is not None:
                    return hit, _demangle(_sym(hit) or "") or None
        return None

    # ----- faults

    def faulted(self):
        t = self.event_thread
        if not t or not t.frames:
            return
        f0 = t.frames[0]
        addr = self.addr
        signame = SIGNALS.get(self.signo, "signal %d" % self.signo)
        if f0.module is None and not f0.name:
            self.jump_into_nowhere(t, f0)
            return
        if addr is not None and addr < 0x10000:
            self.null_pointer(t, addr, signame)
            return
        if f0.module and not f0.module.ours and not f0.module.system:
            self.bad_pointer_into_vendor(t, f0, addr, signame)
            return
        ours = t.first_ours()
        if ours:
            self.bad_pointer_ours(t, ours, addr, signame)

    def jump_into_nowhere(self, t, f0):
        caller = t.frames[1] if len(t.frames) > 1 else None
        pc = f0.pc
        if caller is None or not caller.ours:
            self.report.cause("**Jump to an address that is not code:** the program counter is %s, "
                              "which is in no loaded module." % _hex(pc))
            return
        fn = self.code.function_at(caller.pc)
        call = None
        if fn:
            call = next((x for x in self.code.disassemble(fn[0]) if x.next == caller.pc), None)
        if call is not None and call.target is not None:
            self.flipped_call(t, caller, call, pc)
            return
        found = self.find_value_in_globals(pc)
        mapped = _mapped(pc)
        head = ("**Call into code that is gone:** `%s` called %s, which %s." % (
            caller.label(), _hex(pc), "is in no loaded module" if not mapped else "is not code"))
        if found:
            slot, sym = found
            near = []
            for k in range(1, 4):
                v = _qword(slot + 8 * k)
                if v and v > 0x10000 and not _mapped(v):
                    near.append(_hex(v))
            head += " The address was read from %s%s." % (
                "`%s`" % _describe(slot),
                "; the pointers stored next to it (%s) point to unmapped memory too, so the entry "
                "came from a library that has been unloaded" % ", ".join(near) if near else "")
            base = self._symbol_start(slot)
            refs = self.code.references(base, 1)
            users = sorted({_where(f, i) for f, i in refs})
            if users:
                head += " Code that uses `%s`: %s." % (_demangle(_sym(base) or _hex(base)), ", ".join(users))
        closers = self.code.calls_to("dlclose")
        if closers:
            head += " %s calls dlclose(): the library is unloaded while an entry that points into " \
                    "it is still registered. Remove the entry (unregister) before dlclose(), from " \
                    "the library's shutdown code." % ", ".join(sorted({_where(f, i) for f, i in closers}))
        self.report.cause(head)

    def _symbol_start(self, addr):
        text = _ex("info symbol 0x%x" % addr)
        m = re.match(r"(.+?) \+ (\d+) in", text)
        if m:
            return addr - int(m.group(2))
        return addr

    def find_value_in_globals(self, value):
        packed = struct.pack("<Q", value)
        for mod in self.modules:
            if not mod.ours:
                continue
            for sec in (".data", ".bss"):
                r = mod.range(sec)
                if not r:
                    continue
                try:
                    hit = gdb.selected_inferior().search_memory(r[0], r[1] - r[0], packed)
                except gdb.error:
                    hit = None
                if hit is not None:
                    return hit, _demangle(_sym(hit) or "") or None
        return None

    def flipped_call(self, t, caller, call, pc):
        target = call.target
        hits = []
        rel = (target - call.next) & 0xFFFFFFFF
        for bit in range(32):
            r = rel ^ (1 << bit)
            cand = call.next + (r - (1 << 32) if r & 0x80000000 else r)
            f = self.code.function_at(cand)
            if f and f[0] == cand:
                hits.append((bit, f))
        mod = module_for(self.modules, call.addr)
        diff = ""
        if mod and mod.elf:
            mem = _read(call.addr, call.next - call.addr)
            disk = mod.elf.file_bytes(call.addr - mod.bias, call.next - call.addr)
            if mem and disk and mem != disk:
                for k, (a, b) in enumerate(zip(disk, mem)):
                    if a != b:
                        diff = (" The code in memory differs from the file: byte %d of that call "
                                "instruction is %02x in the file and %02x in memory%s." %
                                (k, a, b, " (one bit)" if bin(a ^ b).count("1") == 1 else ""))
        intended = ""
        if hits:
            bit, f = hits[0]
            intended = (" No function starts there, but `%s` starts at %s, one bit away (bit %d of "
                        "the call's offset): the call meant `%s`." % (
                            f[2].split("(")[0], _hex(f[0]), bit, f[2].split("(")[0]))
        writer = self._code_writer(call.addr)
        if writer:
            self.report.cause(
                "**Your code changed its own machine code:** `%s` calls %s and the process jumped "
                "there, which is not a function.%s%s The program file is fine; the copy in memory "
                "was changed, and %s" % (caller.label(), _hex(target), intended, diff, writer))
            return
        self.report.cause(
            "**Not a bug in your source:** `%s` calls %s and the process jumped there, which is not "
            "a function.%s%s The program file is fine; the copy of the code in memory was changed "
            "(a memory error, or something writing over the code). Check the machine's RAM, and "
            "look for code that writes to /proc/self/mem or makes code pages writable." % (
                caller.label(), _hex(target), intended, diff))

    def _code_writer(self, addr):
        """Code of ours that takes the address of the function holding ``addr`` as data (not to
        call it) and writes memory: the likely writer of a changed instruction."""
        fc = self.code.function_at(addr)
        if not fc:
            return None
        found = []
        for f, insn in self.code.references(fc[0], fc[1] - fc[0]):
            if f[0] == fc[0] or insn.mnem not in ("lea", "mov"):
                continue
            calls = {(i.callee() or "").split("(")[0] for i in self.code.calls_in(f[0])}
            how = sorted(calls & {"pwrite", "pwrite64", "write", "mprotect", "memcpy", "memset",
                                  "process_vm_writev", "ptrace", "open", "open64"})
            texts = []
            for i in self.code.disassemble(f[0]):
                if i.ref is not None and i.mnem == "lea":
                    text = _cstring(i.ref, 64)
                    if text and text.startswith("/proc/"):
                        texts.append(text)
            stores = [i for i in self.code.disassemble(f[0])
                      if i.mnem in ("xor", "or", "and", "mov", "not") and "BYTE PTR [" in i.ops.split(",")[0]]
            if how or texts or stores:
                detail = []
                if texts:
                    detail.append("opens %s" % ", ".join(sorted(set(texts))))
                if how:
                    detail.append("calls %s" % ", ".join(how))
                if stores and not how:
                    detail.append("writes bytes through that pointer")
                found.append("`%s` (%s) takes the address of `%s` as data and %s" % (
                    f[2].split("(")[0], _line(insn.addr), fc[2].split("(")[0], " and ".join(detail)))
        if not found:
            return None
        return "; ".join(sorted(set(found))) + ". That is the writer to fix."

    def null_pointer(self, t, addr, signame):
        ours = t.first_ours()
        if not ours:
            self.report.cause("**%s at %s** (a null pointer plus an offset) with none of your "
                              "code on the stack." % (signame, _hex(addr)))
            return
        fn = self.code.function_at(ours.pc)
        detail = ""
        if fn:
            insns = self.code.disassemble(fn[0])
            loads = [x for x in insns if x.ref is not None and x.addr < ours.pc and not x.stores_ref()
                     and x.mnem == "mov" and x.refsym]
            for ld in reversed(loads):
                value = _qword(ld.ref)
                if value == 0:
                    g = _demangle(ld.refsym)
                    writers = [(f, i) for f, i in self.code.references(ld.ref, 8) if i.stores_ref()]
                    nulls = [(f, i) for f, i in writers if re.search(r",\s*0x0$", i.ops)
                             or self._stores_zero(f, i)]
                    sets = [(f, i) for f, i in writers if (f, i) not in nulls]
                    callers = []
                    for f, i in nulls:
                        for cf, ci in self.code.calls_to(f[0]):
                            callers.append(_where(cf, ci))
                    detail = (" `%s` reads `%s`, which is NULL now. It is cleared by %s%s, and set by "
                              "%s. The clear ran while code that still uses it was in flight: "
                              "check `%s` before use, or (better) stop the users before clearing "
                              "it." % (fn[2].split("(")[0], g,
                                       ", ".join(sorted({_where(f, i) for f, i in nulls})) or "?",
                                       " (called by %s)" % ", ".join(sorted(set(callers))) if callers else "",
                                       ", ".join(sorted({_where(f, i) for f, i in sets})) or "?", g))
                    break
        self.report.cause("**Null pointer:** %s reading %s in `%s`.%s" % (
            signame, _hex(addr), ours.label(), detail))
        g = re.search(r"reads `([^`]+)`, which is NULL", detail)
        self.memory = {"kind": "null", "base": "0x0", "address": _hex(addr),
                       "pointer": g.group(1) if g else None, "function": ours.label().split(" (")[0],
                       "access": "read" if signame == "SIGSEGV" else signame}

    def _stores_zero(self, f, insn):
        if "," not in insn.ops:
            return False
        src = insn.ops.split(",", 1)[1].strip()
        insns = self.code.disassemble(f[0])
        idx = next((k for k, x in enumerate(insns) if x.addr == insn.addr), None)
        if idx is None:
            return False
        for back in range(idx - 1, max(-1, idx - 8), -1):
            x = insns[back]
            if x.sets(src):
                return x.mnem == "xor" and x.ops.replace(" ", "") in ("%s,%s" % (src, src),)
        return False

    def bad_pointer_into_vendor(self, t, f0, addr, signame):
        ours = t.first_ours()
        regs = f0.regs
        head = "**%s in another vendor's code** (`%s`, no debug info) reading %s" % (
            signame, f0.label(), _hex(addr) if addr else "?")
        if not ours:
            self.report.cause(head + ".")
            return
        head += ", called from your `%s`." % ours.label()
        found = None
        values = {v for k, v in regs.items() if k in ("rdi", "rsi", "rdx", "rcx", "rax") and v}
        if addr:
            values.add(addr)
        for mod in self.modules:
            if not mod.ours:
                continue
            for sec in (".data", ".bss"):
                r = mod.range(sec)
                if not r:
                    continue
                data = _read(r[0], r[1] - r[0]) or b""
                for off in range(0, len(data) - 7, 8):
                    p = struct.unpack_from("<Q", data, off)[0]
                    if p < 0x10000 or any(m.in_image(p) for m in self.modules) or not _mapped(p):
                        continue
                    blk = _read(p, 64)
                    if not blk:
                        continue
                    for k in range(0, 64, 8):
                        v = struct.unpack_from("<Q", blk, k)[0]
                        if v > 0x10000 and any(0 <= x - v < 0x10000 for x in values):
                            found = (r[0] + off, p, k, v)
                            break
                    if found:
                        break
                if found:
                    break
            if found:
                break
        if not found:
            self.report.cause(head + " The address is not valid: check what your code passed in.")
            return
        slot, block, field, value = found
        g = _demangle(_sym(slot) or _hex(slot))
        freed = _freed_chunk(block)
        first = _qword(block)
        vt = _sym(first) if first else None
        reused = vt and vt.startswith("vtable for ")
        fname = _field_name(g, field)
        text = head + " The address came from `%s` (value %s)." % (
            fname or "%s->(+%d)" % (g, field), _hex(value))
        if reused:
            freed = True
            text += (" That block now holds a different object: its first word is the vtable of "
                     "`%s`. The memory was freed and reused, so `%s` is a dangling pointer."
                     % (re.sub(r"^vtable for |\+\d+$", "", vt), g))
        elif freed:
            text += (" That block has been freed: its first word is a malloc free-list link, not "
                     "your data, so `%s` is a dangling pointer." % g)
        if True:
            frees = []
            stores = []
            for f, i in self.code.references(slot, 8):
                if i.stores_ref():
                    stores.append((f, i))
            for f, i in self.code.references(slot, 8):
                if i.stores_ref():
                    continue
                calls = [c for c in self.code.calls_in(f[0]) if c.callee() in FREE_CALLS]
                if calls and not any(s[0][0] == f[0] for s in stores):
                    frees.append((f, calls[-1]))
            if frees:
                names = sorted({_where(f, c) for f, c in frees})
                one = "s" if len(names) == 1 else ""
                text += " %s free%s it and never clear%s `%s` afterwards." % (
                    ", ".join(names), one, one, g)
            if stores:
                text += " It is set in %s." % ", ".join(sorted({_where(f, i) for f, i in stores}))
            text += " Fix: set `%s` to NULL when it is freed, and stop users before freeing it." % g
        self.report.cause(text)

    def bad_pointer_ours(self, t, ours, addr, signame):
        self.report.cause("**%s** reading %s in `%s`." % (signame, _hex(addr) if addr else "?", ours.label()))

    # ---------------------------------------------------------------- output

    def render(self):
        out = []
        exe = gdb.current_progspace().filename or "?"
        sig = SIGNALS.get(self.signo, "signal %s" % self.signo) if self.signo else "no signal"
        out.append("## Core triage: %s, %s, %s" % (_base(exe), sig, _count(len(self.threads), "thread")))
        if self.abort_msg:
            out.append("glibc said: \"%s\"" % self.abort_msg)
        if self.addr is not None and self.signo in (7, 11):
            out.append("Fault address: %s" % _hex(self.addr))
        out.append("")
        if self.report.causes:
            out.append("### Most likely cause")
            for c in self.report.causes:
                out.append("- " + c)
            out.append("")
        for n in self.report.notes:
            out.append("- " + n)
        if self.report.notes:
            out.append("")
        ours = [m for m in self.modules if m.ours]
        vendor = [m for m in self.modules if not m.ours and not m.system]
        out.append("Your modules (have debug info): %s" % (", ".join(m.name for m in ours) or "none found"))
        if vendor:
            out.append("Other vendors' modules (no debug info): %s" % ", ".join(m.name for m in vendor))
        out.append("")
        t = self.event_thread
        if t:
            out.append("### Stack of thread %d (LWP %d), which %s" % (
                t.num, t.lwp, "got the signal" if self.signo else "was current"))
            out.extend(_render_frames(t.frames))
            out.append("")
        flagged = [x for x in self.threads if x.num in self.flagged and x is not t]
        if flagged:
            out.append("### Threads worth a look")
            for x in flagged:
                out.append("Thread %d (LWP %d): %s" % (x.num, x.lwp, self.flagged[x.num]))
                out.extend(_render_frames(x.frames, limit=8))
            out.append("")
        rest = [x for x in self.threads if x is not t and x.num not in self.flagged]
        if rest:
            out.append("### Other threads")
            groups = {}
            for x in rest:
                groups.setdefault(x.key(), []).append(x)
            for key, members in sorted(groups.items(), key=lambda kv: -len(kv[1])):
                lead = members[0]
                top = lead.first_ours()
                what = WAIT_WORDS.get(lead.state, "running" if lead.state == "running" else "")
                where = top.label() if top else (lead.frames[0].label() if lead.frames else "?")
                out.append("- %d x %s in %s (threads %s)" % (
                    len(members), what or "thread", where, _ranges([m.num for m in members])))
            out.append("")
        out.append("### Next")
        nxt = list(dict.fromkeys(self.report.next))
        if t:
            nxt.append("thread %d, then `frame N` and `info locals` on your frames" % t.num)
        nxt.append("`thread apply all bt` for every stack, `info sharedlibrary` for the modules")
        for n in nxt:
            out.append("- " + n)
        return "\n".join(out).replace("\0", "\\0")


def _not_header(t, fr):
    """fr, or when it is inlined from a header (std::mutex::lock), the first frame of ours below it."""
    if fr is None or not fr.header:
        return fr
    below = t.frames[t.frames.index(fr) + 1:]
    return next((f for f in below if f.ours and not f.header), fr)


def picture(tr):
    """What the crash map draws (see crash_map in the server): the stacks, the lock cycle, and
    the report's sentences, as plain JSON-ready data."""
    def frame(f):
        name = f.label().split(" (")[0]
        return {"name": name, "source": f.path or f.line, "user": f.ours,
                "module": f.module.name if f.module else None}

    def plain(name):
        return name.strip("`")

    # A watchdog that aborts on purpose is not where it broke: draw it as the thread that
    # stopped the process, and let the cause's threads take the red.
    on_request = any("on purpose" in n for n in tr.report.notes)
    threads, index = [], {}
    ordered = ([tr.event_thread] if tr.event_thread else []) + \
        [t for t in tr.threads if t.num in tr.flagged and t is not tr.event_thread]
    for t in ordered:
        index[t.num] = len(threads)
        threads.append({"ids": [t.num], "aliases": ["lwp %d" % t.lwp], "title": "thread %d" % t.num,
                        "label": ("stopped the process on purpose (%s)" % SIGNALS.get(tr.signo, "signal")
                                  if on_request else "got %s" % SIGNALS.get(tr.signo, "the signal"))
                        if t is tr.event_thread and tr.signo
                        else tr.flagged.get(t.num, WAIT_WORDS.get(t.state, t.state)),
                        "event": t is tr.event_thread and bool(tr.signo) and not on_request, "important": True,
                        "frames": [frame(f) for f in t.frames[:40]]})
    groups = {}
    for t in tr.threads:
        if t.num not in index:
            groups.setdefault(t.key(), []).append(t)
    for key, members in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        lead = members[0]
        threads.append({"ids": [m.num for m in members], "aliases": [],
                        "title": "threads %s" % _ranges([m.num for m in members]) if len(members) > 1
                        else "thread %d" % lead.num,
                        "label": WAIT_WORDS.get(lead.state, lead.state) or "thread",
                        "frames": [frame(f) for f in lead.frames[:40]]})
    links, sequence = [], []
    for t, held, waits in tr.cycle:
        for mutex, fr in held:
            if fr is not None:
                links.append({"thread": index[t.num], "function": frame(fr)["name"],
                              "object": plain(tr._name(mutex)), "kind": "holds", "evidence": "dump",
                              "text": "thread %d holds %s" % (t.num, plain(tr._name(mutex)))})
        top = t.first_ours()
        if top is not None:
            links.append({"thread": index[t.num], "function": frame(top)["name"],
                          "object": plain(tr._name(waits)), "kind": "waits for", "evidence": "dump",
                          "text": "thread %d waits for %s" % (t.num, plain(tr._name(waits)))})
    for t, held, _ in tr.cycle:
        for mutex, fr in held:
            if fr is not None:
                sequence.append({"text": "Thread %d takes %s in %s." % (t.num, plain(tr._name(mutex)), frame(fr)["name"]),
                                 "frames": [[index[t.num], frame(fr)["name"]]], "objects": [plain(tr._name(mutex))],
                                 "kinds": ["holds"], "source": tr.lock_line(mutex, fr) or fr.path or fr.line})
    for n, (t, _, waits) in enumerate(tr.cycle):
        top = t.first_ours()
        other = tr.cycle[(n + 1) % len(tr.cycle)][0]
        if top is not None:
            sequence.append({"text": "Thread %d then asks for %s in %s, but thread %d holds it, so it waits."
                                     % (t.num, plain(tr._name(waits)), frame(top)["name"], other.num),
                             "frames": [[index[t.num], frame(top)["name"]]], "objects": [plain(tr._name(waits))],
                             "kinds": ["waits for"], "source": top.path or top.line})
    exe = _base(gdb.current_progspace().filename or "?")
    facts = []
    t = tr.event_thread
    if tr.signo and t:
        fact = "Thread %d got %s" % (t.num, SIGNALS.get(tr.signo, "signal %d" % tr.signo))
        if tr.addr is not None and tr.signo in (7, 11):
            fact += " at address %s" % _hex(tr.addr)
        top = t.first_ours()
        facts.append(fact + (" in %s." % top.label() if top else "."))
    elif t:
        facts.append("No thread got a fatal signal; thread %d was current when the core was written." % t.num)
    if tr.abort_msg:
        facts.append("glibc said: \"%s\"." % tr.abort_msg)
    sig = SIGNALS.get(tr.signo, "signal %s" % tr.signo) if tr.signo else "hang"
    return {
        "title": "%s, %s" % (exe, "hang (stopped on purpose with %s)" % sig if on_request else sig),
        "platform": "linux-core",
        "thread_count": len(tr.threads),
        "user_modules": [m.name for m in tr.modules if m.ours],
        "facts": facts,
        "findings": list(tr.report.causes),
        "notes": list(tr.report.notes),
        "warnings": [],
        "threads": threads,
        "links": links,
        "sequence": sequence,
        "memory": tr.memory,
        "process": {"name": exe, "pid": tr.pid},
        "modules": [{"name": m.name, "kind": "yours" if m.ours else ("system" if m.system else "vendor"),
                     "side": "user"} for m in tr.modules],
    }


def triage_picture(ours_hint=None):
    tr = Triage(ours_hint)
    tr.run()
    return json.dumps(picture(tr))


def _render_frames(frames, limit=MAX_SHOWN_FRAMES):
    out = []
    shown = 0
    for i, f in enumerate(frames):
        if shown >= limit:
            out.append("    ... %d more" % (len(frames) - i))
            break
        if not f.ours and not f.sigtramp and i > 0 and f.module and f.module.system and \
                (f.name or "").startswith(("start_thread", "clone", "__libc_start", "_start")):
            continue
        mark = ">" if f.ours else " "
        out.append("  %s #%-2d %s" % (mark, i, f.label()))
        shown += 1
    return out


def _count(n, noun):
    return "%d %s%s" % (n, noun, "" if n == 1 else "s")


def _ranges(nums):
    nums = sorted(nums)
    out = []
    start = prev = None
    for n in nums:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append(str(start) if start == prev else "%d-%d" % (start, prev))
            start = prev = n
    if start is not None:
        out.append(str(start) if start == prev else "%d-%d" % (start, prev))
    return ", ".join(out)


def triage(ours_hint=None):
    return Triage(ours_hint).run()


if __name__ == "__main__":
    print(triage())
