"""The dump viewer: open a dump and look through it in a browser.

    mcp-windbg view <dump> [--source-dir DIR] [--port N]

One debugger session stays open behind a small HTTP server on 127.0.0.1. The page starts on
the crash map (the whole system, where the problem sits, memory, the story) and lets a person
go anywhere from there, as in WinDbg: every thread's stack and a frame's variables, any address
as bytes and as what it is (heap, stack, module, pool), the module list, and a console for the
debugger's own commands.

The same four dump kinds as the MCP server: Windows user-mode (cdb) and kernel (kd) dumps,
Linux cores (gdb) and Linux kernel dumps (drgn). Each kind is a :class:`Backend` that turns
the questions the page asks into that debugger's commands.
"""

from __future__ import annotations

import http.server
import json
import os
import re
import secrets
import socketserver
import string
import threading
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import crash_map
from . import thread_triage as tt

PAGE = Path(__file__).with_name("viewer.html")
MAX_MEMORY = 4096
MAX_FRAMES = 200
_SOURCE_SUFFIXES = {".c", ".cc", ".cpp", ".cxx", ".c++", ".h", ".hh", ".hpp", ".hxx", ".inl", ".ipp",
                    ".rs", ".go", ".s", ".asm", ".m", ".mm"}
_HEX = re.compile(r"^(?:0x)?[0-9a-fA-F`]{1,17}$")


def _addr(text: str) -> int:
    text = str(text).strip().replace("`", "")
    if not _HEX.match(text):
        raise ValueError(f"not an address: {text!r}")
    return int(text, 16)


def _rows(data: bytes, base: int, missing: Sequence[int] = ()) -> Dict[str, Any]:
    return {"address": f"0x{base:x}", "bytes": data.hex(), "length": len(data)}


# --- backends ---------------------------------------------------------------------------

class Backend:
    """What the page asks of a dump, for one debugger."""

    kind = "?"
    platform = "?"

    def __init__(self, dump: str, source_dirs: Sequence[str] = (), symbols: Optional[str] = None):
        self.dump = dump
        self.source_dirs = [d for d in source_dirs if d] or [str(Path(dump).resolve().parent)]
        self.symbols = symbols
        self.lock = threading.RLock()
        self._map: Optional[Dict[str, Any]] = None

    # Every backend gives these.
    def crash_map(self) -> Dict[str, Any]:
        raise NotImplementedError

    def threads(self) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def stack(self, thread: str) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def variables(self, thread: str, frame: int) -> List[str]:
        raise NotImplementedError

    def memory(self, address: int, length: int) -> Dict[str, Any]:
        raise NotImplementedError

    def describe(self, address: int) -> List[str]:
        raise NotImplementedError

    def modules(self) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def command(self, text: str) -> str:
        raise NotImplementedError

    def close(self) -> None:
        pass

    def info(self) -> Dict[str, Any]:
        return {"dump": self.dump, "kind": self.kind, "platform": self.platform,
                "console": {"cdb": "cdb", "kd": "kd", "gdb": "gdb", "drgn": "drgn (Python)"}[self.kind]}

    def source(self, path: str, line: int, around: int = 12) -> Dict[str, Any]:
        found = crash_map._Builder.resolve(_SourceFinder(self.source_dirs), path) if path else None
        # Source files only: the page must not become a way to read any file on the machine.
        if not found or found.suffix.lower() not in _SOURCE_SUFFIXES:
            return {"path": path, "found": False, "lines": {}}
        text = Path(found).read_text(encoding="utf-8", errors="replace").splitlines()
        lo, hi = max(1, line - around), min(len(text), line + around)
        return {"path": path, "file": str(found), "found": True,
                "lines": {str(n): text[n - 1] for n in range(lo, hi + 1)}}


class _SourceFinder:
    """Just enough of crash_map._Builder for its resolve(): the source folders."""

    def __init__(self, dirs: Sequence[str]):
        self.source_dirs = [Path(d) for d in dirs]
        self._found: Dict[str, Optional[Path]] = {}


_PROMPT_RE = re.compile(r"^\s*(?:\d+:\d+(?::[\w-]+)?|\d+: kd)> ?")
_PROGRESS_RE = re.compile(r"^\s*Mapping [\w ]+ regions\.\.\.\s*$")
_DML_NOISE = ("Browse module", "Set bu breakpoint", "Building memory map:")


def _clean_windows(lines: Sequence[str]) -> List[str]:
    """Debugger output without the prompt the reply starts with and without the text of
    WinDbg's clickable links (`ln` prints "Browse module" and "Set bu breakpoint")."""
    out: List[str] = []
    repeats = 0
    for line in lines:
        line = _PROMPT_RE.sub("", line)
        if not line.strip() or line.strip().startswith(_DML_NOISE) or _PROGRESS_RE.match(line):
            continue
        if line.startswith("Unable to get ") and out and out[-1].startswith("Unable to get "):
            repeats += 1
            continue
        if repeats:
            out.append(f"  (and {repeats} more like it)")
            repeats = 0
        out.append(line)
    if repeats:
        out.append(f"  (and {repeats} more like it)")
    return out


class WindowsBackend(Backend):
    """cdb (user-mode) or kd (kernel) over a Windows dump."""

    def __init__(self, dump, source_dirs=(), symbols=None, kernel=False):
        super().__init__(dump, source_dirs, symbols)
        self.kernel = kernel
        self.kind = "kd" if kernel else "cdb"
        self.platform = "windows-kernel" if kernel else "windows-user"
        if kernel:
            from .kd_session import KDSession
            self.session = KDSession(dump_path=dump, symbols_path=symbols, timeout=600)
        else:
            from .cdb_session import CDBSession
            self.session = CDBSession(dump_path=dump, symbols_path=symbols, timeout=600)
        self._picture: Optional[Dict[str, Any]] = None
        self._lines_on = False

    def run(self, command: str, timeout: int = 600) -> List[str]:
        with self.lock:
            if not self._lines_on:
                self.session.send_command(".lines -e", timeout=timeout)
                self._lines_on = True
            return _clean_windows(self.session.send_command(command, timeout=timeout))

    def crash_map(self):
        if self._map is None:
            if self.kernel:
                from . import kernel_triage
                with self.lock:
                    k, report = kernel_triage.run_kernel_triage(self.session, 600)
                self._picture = kernel_triage.picture(k, report)
                self._map = crash_map.build_picture_model(self._picture, source_dirs=self.source_dirs)
            else:
                with self.lock:
                    triage = tt.run_triage(self.session, 600)
                self._map = crash_map.build_model(triage, source_dirs=self.source_dirs)
        return self._map

    def threads(self):
        if self.kernel:
            # A kernel dump has thousands of threads; the ones the triage read, then any
            # thread the person types an address for.
            out = [{"id": "fault", "title": "faulting stack (kn)", "label": "the CPU that stopped"}]
            for tw in self.crash_map()["towers"]:
                m = re.search(r"thread ([0-9a-f`]+)", tw["title"], re.I)
                if m:
                    out.append({"id": m.group(1), "title": tw["title"], "label": tw["label"]})
            return out
        model = self.crash_map()
        label = {n: tw for tw in model["towers"] for n in tw["threads"]}
        out = []
        for t in tt.parse_threads(self.run("~")):
            tw = label.get(t.index)
            out.append({"id": str(t.index), "title": f"thread {t.index}" + (f" ({t.name})" if t.name else ""),
                        "label": tw["label"] if tw else "", "tid": t.tid,
                        "top": next((f["short"] for f in tw["frames"] if f.get("user")), tw["frames"][0]["short"]
                                    if tw and tw["frames"] else "") if tw else "",
                        "event": bool(tw and tw["event"] and t.index in tw["threads"][:1])})
        return out

    def _stack_command(self, thread: str) -> str:
        if self.kernel:
            if thread == "fault":
                return f".cxr; kn {MAX_FRAMES}"
            return f".thread /p /r {_addr(thread):x}; kn {MAX_FRAMES}"
        return f"~{int(thread)}kn {MAX_FRAMES}"

    def stack(self, thread):
        frames = tt.parse_frames(self.run(self._stack_command(thread)))
        yours = {m["name"].lower() for m in self.crash_map().get("system", {}).get("modules", [])
                 if m["kind"] == "yours"}
        return [{"n": f.number, "name": f.site or f.name, "function": f.name, "source": f.source,
                 "module": f.name.split("!", 1)[0] if "!" in f.name else None,
                 "user": "!" in f.name and f.name.split("!", 1)[0].lower() in yours} for f in frames]

    def variables(self, thread, frame):
        switch = (".cxr; " if thread == "fault" else f".thread /p /r {_addr(thread):x}; ") if self.kernel \
            else f"~{int(thread)}s; "
        return tt.parse_variables(self.run(f"{switch}.frame 0n{int(frame)}; dv /t /v"))

    def memory(self, address, length):
        from .code_refs import _db_bytes
        length = max(1, min(int(length), MAX_MEMORY))
        data = _db_bytes(self.run(f"db {address:x} L{length:x}"))
        return _rows(data, address)

    def describe(self, address):
        out = [line for line in self.run(f"ln {address:x}") if line.strip()][:4]
        if self.kernel:
            out += [line for line in self.run(f"!pool {address:x} 2") if line.strip()][:12]
            out += [line for line in self.run(f"!pte {address:x}") if line.strip()][:8]
        else:
            out += [line for line in self.run(f"!address {address:x}") if line.strip()][:24]
        return out

    def modules(self):
        out = []
        for line in self.run("lm"):
            m = re.match(r"^([0-9a-f`]{8,17})\s+([0-9a-f`]{8,17})\s+(\S+)\s+(.*)$", line.strip(), re.I)
            if m:
                out.append({"name": m.group(3), "start": "0x" + m.group(1).replace("`", ""),
                            "end": "0x" + m.group(2).replace("`", ""), "symbols": m.group(4).strip()})
        kinds = {m["name"].lower(): m["kind"] for m in self.crash_map().get("system", {}).get("modules", [])}
        for m in out:
            m["kind"] = kinds.get(m["name"].lower(), "yours" if "private" in m["symbols"].lower() else "system")
        return out

    def command(self, text):
        return "\n".join(self.run(text))

    def close(self):
        try:
            self.session.shutdown()
        except Exception:
            pass


class GdbBackend(Backend):
    kind = "gdb"
    platform = "linux-core"

    def __init__(self, dump, source_dirs=(), symbols=None, executable=None):
        super().__init__(dump, source_dirs, symbols)
        from .gdb_session import GDBSession
        self.session = GDBSession(dump, executable=executable, solib_search_path=symbols, timeout=600)

    def run(self, command, timeout=600):
        with self.lock:
            return self.session.send_command(command, timeout)

    def crash_map(self):
        if self._map is None:
            with self.lock:
                picture = self.session.triage_picture(600)
            self._map = crash_map.build_picture_model(picture, source_dirs=self.source_dirs)
        return self._map

    def threads(self):
        model = self.crash_map()
        label = {n: tw for tw in model["towers"] for n in tw["threads"]}
        out = []
        for line in self.run("info threads"):
            m = re.match(r"^\s*(\*)?\s*(\d+)\s+(Thread \S+ \(LWP (\d+)\)|LWP (\d+)|process \d+)\s+(.*)$", line)
            if not m:
                continue
            n = int(m.group(2))
            tw = label.get(n)
            out.append({"id": str(n), "title": f"thread {n}" + (f" (LWP {m.group(4) or m.group(5)})"
                                                                 if (m.group(4) or m.group(5)) else ""),
                        "label": tw["label"] if tw else "", "top": re.sub(r"^0x[0-9a-f]+ in ", "", m.group(6))[:120],
                        "event": bool(tw and tw["event"])})
        return out

    def stack(self, thread):
        lines = self.run(f"thread {int(thread)}") and self.run(f"bt {MAX_FRAMES}")
        frames = []
        for line in lines:
            m = re.match(r"^#(\d+)\s+(?:0x([0-9a-f]+) in )?(.+?)(?: \(.*?\))?(?: at (\S+:\d+)| from (\S+))?\s*$", line)
            if not m:
                continue
            name = m.group(3).strip()
            user_names = getattr(self, "_user_names", None)
            if user_names is None:
                user_names = self._user_names = {f["short"] for tw in self.crash_map()["towers"]
                                                 for f in tw["frames"] if f.get("user")}
            frames.append({"n": int(m.group(1)), "name": name, "function": name.split("(")[0].strip(),
                           "user": name.split("(")[0].strip() in user_names,
                           "source": m.group(4), "module": os.path.basename(m.group(5)) if m.group(5) else None,
                           "pc": "0x" + m.group(2) if m.group(2) else None})
        return frames

    def variables(self, thread, frame):
        self.run(f"thread {int(thread)}")
        self.run(f"frame {int(frame)}")
        out = []
        for cmd in ("info args", "info locals"):
            for line in self.run(cmd):
                if " = " in line and not line.startswith(("No ", "#")):
                    out.append(line.strip())
        return out

    def memory(self, address, length):
        length = max(1, min(int(length), MAX_MEMORY))
        data = bytearray()
        for line in self.run(f"x/{length}xb 0x{address:x}"):
            if ":" not in line:
                continue
            for tok in line.split(":", 1)[1].split():
                if re.match(r"^0x[0-9a-f]{2}$", tok):
                    data.append(int(tok, 16))
        return _rows(bytes(data), address)

    def _segments(self):
        if getattr(self, "_segs", None) is None:
            segs = []
            for line in self.run("info files"):
                m = re.match(r"^\s*0x([0-9a-f]+) - 0x([0-9a-f]+) is (\S+)(?: in (\S+))?", line)
                if m:
                    segs.append((int(m.group(1), 16), int(m.group(2), 16), m.group(3), m.group(4)))
            files = []
            for line in self.run("info proc mappings"):
                parts = line.split()
                if len(parts) >= 5 and parts[0].startswith("0x"):
                    try:
                        files.append((int(parts[0], 16), int(parts[1], 16), parts[-1]))
                    except ValueError:
                        pass
            stacks = {}
            for line in self.run("thread apply all p/x $sp"):
                m = re.match(r"^Thread (\d+) ", line)
                if m:
                    current = int(m.group(1))
                m2 = re.match(r"^\$\d+ = (0x[0-9a-f]+)", line)
                if m2 and "current" in locals():
                    stacks[current] = int(m2.group(1), 16)
            self._segs = (segs, files, stacks)
        return self._segs

    def describe(self, address):
        out = [line.strip() for line in self.run(f"info symbol 0x{address:x}")
               if line.strip() and not line.startswith("No symbol")]
        segs, files, stacks = self._segments()
        mapped = next((f for f in files if f[0] <= address < f[1]), None)
        seg = next((g for g in segs if g[0] <= address < g[1]), None)
        if mapped:
            out.append(f"In {mapped[2]} (mapped 0x{mapped[0]:x}-0x{mapped[1]:x})")
        elif seg:
            owner = [n for n, sp in stacks.items() if seg[0] <= sp < seg[1]]
            if owner:
                out.append(f"On the stack of thread {owner[0]} (its stack pointer is 0x{stacks[owner[0]]:x}; "
                           f"the stack grows down from 0x{seg[1]:x})")
            else:
                out.append(f"Anonymous memory 0x{seg[0]:x}-0x{seg[1]:x} saved in the core: the heap, a malloc "
                           "arena of a thread, or another mapping without a file")
                raw = self.memory(address - 16, 16)["bytes"]
                if len(raw) == 32:
                    size = int.from_bytes(bytes.fromhex(raw[16:]), "little")
                    if 32 <= (size & ~7) <= (1 << 24) and (size & ~7) % 16 == 0:
                        out.append(f"If this is the start of a malloc block, its header says {(size & ~7) - 8} "
                                   f"usable bytes (the size word is 0x{size:x})")
        else:
            out.append("Not in the core: this address was not mapped, or the core did not save it")
        for line in self.run(f"info line *0x{address:x}"):
            if line.startswith("Line"):
                out.append(line.strip())
        return out

    def modules(self):
        kinds = {m["name"]: m["kind"] for m in self.crash_map().get("system", {}).get("modules", [])}
        out = []
        for line in self.run("info sharedlibrary"):
            m = re.match(r"^(0x[0-9a-f]+)\s+(0x[0-9a-f]+)\s+(\S+)\s+(?:\(\*\)\s+)?(\S+)\s*$", line.strip())
            if m:
                name = os.path.basename(m.group(4))
                out.append({"name": name, "start": m.group(1), "end": m.group(2), "symbols": m.group(3),
                            "path": m.group(4), "kind": kinds.get(name, "system")})
        exe = self.session.executable
        if exe:
            name = os.path.basename(exe)
            out.insert(0, {"name": name, "start": "", "end": "", "symbols": "", "path": exe,
                           "kind": kinds.get(name, "yours")})
        return out

    def command(self, text):
        return "\n".join(self.run(text))

    def close(self):
        self.session.shutdown()


class DrgnBackend(Backend):
    kind = "drgn"
    platform = "linux-kernel"

    def __init__(self, dump, source_dirs=(), symbols=None, vmlinux=None):
        super().__init__(dump, source_dirs, symbols)
        from .vmcore_triage import VmcoreSession
        self.session = VmcoreSession(dump, vmlinux)
        self.prog = self.session.prog

    def crash_map(self):
        if self._map is None:
            with self.lock:
                picture = self.session.picture()
            self._map = crash_map.build_picture_model(picture, source_dirs=self.source_dirs)
        return self._map

    def threads(self):
        from drgn.helpers.linux.pid import for_each_task
        model = self.crash_map()
        label = {n: tw for tw in model["towers"] for n in tw["threads"]}
        out = []
        with self.lock:
            for t in for_each_task(self.prog):
                pid = int(t.pid)
                comm = t.comm.string_().decode("utf-8", "replace")
                tw = label.get(pid)
                try:
                    state = t.__state.value_()
                except Exception:
                    state = None
                out.append({"id": str(pid), "title": f"{comm} (pid {pid})", "label": tw["label"] if tw else
                            ("running" if state == 0 else "sleeping" if state == 1 else
                             "uninterruptible" if state == 2 else ""), "event": bool(tw and tw["event"])})
        # The towers first, then running and blocked tasks, then the rest.
        order = {"": 3, "sleeping": 2}
        out.sort(key=lambda t: (0 if t["id"] in {str(n) for n in label} else order.get(t["label"], 1), int(t["id"])))
        return out

    def stack(self, thread):
        with self.lock:
            trace = self.prog.stack_trace(int(thread))
            out = []
            for n, f in enumerate(trace):
                try:
                    src = f.source()
                    source = f"{src[0]}:{src[1]}"
                except (LookupError, AttributeError, TypeError, ValueError):
                    source = None
                try:
                    module = self.prog.module(f.pc).name
                except Exception:
                    module = None
                out.append({"n": n, "name": f.name or f"0x{f.pc:x}", "function": f.name or f"0x{f.pc:x}",
                            "source": source, "module": module, "pc": f"0x{f.pc:x}",
                            "user": module in self.session_ours()})
            return out

    def session_ours(self):
        return {m["name"] for m in self.crash_map().get("system", {}).get("modules", []) if m["kind"] == "yours"}

    def variables(self, thread, frame):
        with self.lock:
            f = self.prog.stack_trace(int(thread))[int(frame)]
            out = []
            for name in f.locals():
                try:
                    value = f[name]
                    text = value.format_(dereference=False, symbolize=True)
                except Exception as e:
                    text = f"<{type(e).__name__}>"
                out.append(f"{name} = {text}"[:400])
            return out

    def memory(self, address, length):
        length = max(1, min(int(length), MAX_MEMORY))
        with self.lock:
            data = bytearray()
            # Read page by page, so an unmapped page ends the run instead of failing it.
            pos = address
            while pos < address + length:
                chunk = min(address + length - pos, 4096 - (pos % 4096))
                try:
                    data += self.prog.read(pos, chunk)
                except Exception:
                    break
                pos += chunk
        return _rows(bytes(data), address)

    def describe(self, address):
        out = []
        with self.lock:
            try:
                sym = self.prog.symbol(address)
                out.append(f"{sym.name}+0x{address - sym.address:x}")
            except LookupError:
                pass
            try:
                from drgn.helpers.linux.slab import slab_object_info
                info = slab_object_info(self.prog, address)
                if info is not None:
                    out.append(f"slab object of cache {info.slab_cache.name.string_().decode()} at "
                               f"0x{info.address:x}, {'allocated' if info.allocated else 'free'}")
            except Exception:
                pass
            try:
                out.append(f"in module {self.prog.module(address).name}")
            except Exception:
                pass
        return out or ["Nothing known about this address."]

    def modules(self):
        kinds = {m["name"]: m["kind"] for m in self.crash_map().get("system", {}).get("modules", [])}
        out = []
        with self.lock:
            try:
                from drgn.helpers.linux.module import for_each_module
                for m in for_each_module(self.prog):
                    name = m.name.string_().decode()
                    try:
                        base = m.mem[0].base.value_()
                        size = m.mem[0].size.value_()
                        rng = (f"0x{base:x}", f"0x{base + size:x}")
                    except Exception:
                        rng = ("", "")
                    out.append({"name": name, "start": rng[0], "end": rng[1], "symbols": "",
                                "kind": kinds.get(name, "vendor")})
            except Exception:
                pass
        out.insert(0, {"name": "vmlinux", "start": "", "end": "", "symbols": "", "kind": "system"})
        return out

    def command(self, text):
        with self.lock:
            return self.session.run(text)


def marks(memory: Optional[Dict[str, Any]], address: int, length: int) -> List[Dict[str, Any]]:
    """The parts of the triage's memory picture that fall in [address, address + length):
    the block, its damaged neighbour's header, the next block, and the write that ran past."""
    if not memory or memory.get("kind") != "overrun":
        return []
    try:
        base = int(memory["base"], 16)
    except (KeyError, ValueError):
        return []
    out = []
    for role in ("block", "header", "next", "write"):
        part = memory.get(role)
        if not part:
            continue
        lo = base + int(part["offset"])
        hi = lo + int(part["size"])
        if hi <= address or lo >= address + length:
            continue
        label = part.get("label", role)
        if role == "header" and part.get("damaged"):
            label += ", damaged"
        if role == "write" and part.get("at_least"):
            label += " (at least this far)"
        out.append({"role": role, "start": max(lo, address) - address, "end": min(hi, address + length) - address,
                    "label": label, "evidence": part.get("evidence", "dump")})
    return out


def detect(dump: str) -> str:
    """cdb, kd, gdb or drgn, from the file's first bytes."""
    with open(dump, "rb") as handle:
        head = handle.read(64)
    if head[:4] == b"MDMP":
        return "cdb"
    if head[:4] == b"PAGE":
        return "kd"
    if head[:4] == b"\x7fELF" or head[:8] in (b"KDUMP   ",) or head[:8].startswith(b"makedump"):
        name = Path(dump).name.lower()
        if head[:4] != b"\x7fELF" or "vmcore" in name or "kdump" in name:
            return "drgn"
        return "gdb"
    raise ValueError(f"{dump}: not a dump this viewer knows (Windows .dmp, Linux core, vmcore)")


def open_backend(dump: str, kind: Optional[str] = None, source_dirs: Sequence[str] = (),
                 symbols: Optional[str] = None, executable: Optional[str] = None,
                 vmlinux: Optional[str] = None) -> Backend:
    kind = kind or detect(dump)
    if kind in ("cdb", "kd"):
        return WindowsBackend(dump, source_dirs, symbols, kernel=kind == "kd")
    if kind == "gdb":
        return GdbBackend(dump, source_dirs, symbols, executable)
    if kind == "drgn":
        return DrgnBackend(dump, source_dirs, symbols, vmlinux)
    raise ValueError(f"unknown kind {kind}")


# --- HTTP -------------------------------------------------------------------------------

class _Handler(http.server.BaseHTTPRequestHandler):
    backend: Backend
    token: str
    port: int

    def log_message(self, *args):  # quiet
        pass

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, value: Any, status: int = 200) -> None:
        self._send(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _allowed(self, query: Dict[str, List[str]]) -> bool:
        # Only this machine, and only a page that got the token: another site the browser
        # has open cannot drive the debugger (DNS rebinding changes the Host header).
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            return False
        given = self.headers.get("X-Token") or (query.get("t") or [""])[0]
        return secrets.compare_digest(given, self.token)

    def do_GET(self):
        self._dispatch(None)

    def do_POST(self):
        length = min(int(self.headers.get("Content-Length") or 0), 1 << 20)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            body = {}
        self._dispatch(body)

    def _dispatch(self, body: Optional[Dict[str, Any]]) -> None:
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        if not self._allowed(q):
            return self._send(403, b"forbidden", "text/plain")
        arg = lambda name, default="": (q.get(name) or [default])[0]  # noqa: E731
        b = self.backend
        try:
            if url.path == "/":
                html = PAGE.read_text(encoding="utf-8").replace("__TOKEN__", self.token)
                return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            if url.path == "/map":
                html = crash_map.render_html(b.crash_map())
                return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            if url.path == "/api/info":
                return self._json(b.info())
            if url.path == "/api/map":
                return self._json(b.crash_map())
            if url.path == "/api/threads":
                return self._json(b.threads())
            if url.path == "/api/stack":
                return self._json(b.stack(arg("thread")))
            if url.path == "/api/vars":
                return self._json(b.variables(arg("thread"), int(arg("frame", "0"))))
            if url.path == "/api/memory":
                address = _addr(arg("address"))
                length = int(arg("length", "256"))
                return self._json({**b.memory(address, length), "about": b.describe(address),
                                   "marks": marks(b.crash_map().get("memory"), address, length)})
            if url.path == "/api/modules":
                return self._json(b.modules())
            if url.path == "/api/source":
                return self._json(b.source(arg("path"), int(arg("line", "1"))))
            if url.path == "/api/command" and body is not None:
                return self._json({"output": b.command(str(body.get("command", "")))})
            return self._send(404, b"not found", "text/plain")
        except Exception as e:  # the page shows the error; the server keeps serving
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)


class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def start(backend: Backend, port: int = 0):
    """Start serving in a background thread: (server, url)."""
    token = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(32))
    handler = type("Handler", (_Handler,), {"backend": backend, "token": token})
    server = _Server(("127.0.0.1", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/?t={token}"


def serve(backend: Backend, port: int = 0, open_browser: bool = True) -> None:
    server, url = start(backend, port)
    print(f"Dump viewer for {backend.dump}\nOpen {url}\nCtrl+C to stop.", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        backend.close()


def main(argv: Optional[Sequence[str]] = None) -> None:
    import argparse
    p = argparse.ArgumentParser(prog="mcp-windbg view", description="Open a crash dump in the browser.")
    p.add_argument("dump", help="A Windows .dmp (user or kernel), a Linux core, or a Linux vmcore")
    p.add_argument("--kind", choices=["cdb", "kd", "gdb", "drgn"], help="Override what the file is")
    p.add_argument("--source-dir", action="append", default=[], help="Folder with the source (repeatable)")
    p.add_argument("--symbols", help="Symbol path (Windows) or library folders (Linux)")
    p.add_argument("--executable", help="Linux core: the program that crashed")
    p.add_argument("--vmlinux", help="Linux vmcore: the kernel image with debug info")
    p.add_argument("--port", type=int, default=0, help="Port on 127.0.0.1 (default: any free one)")
    p.add_argument("--no-browser", action="store_true", help="Print the address instead of opening it")
    a = p.parse_args(argv)
    backend = open_backend(a.dump, a.kind, a.source_dir, a.symbols, a.executable, a.vmlinux)
    print("Reading the dump...", flush=True)
    backend.crash_map()
    serve(backend, a.port, not a.no_browser)
