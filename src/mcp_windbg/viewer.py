"""The dump viewer: open a dump and look through it in a browser.

    crashwhy view <dump> [--source-dir DIR] [--port N]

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
import time
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import crash_map
from . import thread_triage as tt

UI = Path(__file__).with_name("viewer_ui")
#: The page's scripts, one file per part, run in this order as one script.
UI_SCRIPTS = ["core", "icons", "dock", "prefs", "ribbon", "file", "keyboard", "panes", "threads", "frame", "watch",
              "script", "memory", "reports", "modules", "command", "notes", "state", "claude", "main"]


def page_html() -> str:
    """The page as one document: the stylesheet and the scripts inlined, so it needs no other
    request and its Content-Security-Policy can stay inline-only."""
    html = (UI / "index.html").read_text(encoding="utf-8")
    css = (UI / "viewer.css").read_text(encoding="utf-8")
    js = "\n".join(f"// --- {name}.js\n" + (UI / "js" / f"{name}.js").read_text(encoding="utf-8")
                   for name in UI_SCRIPTS)
    return html.replace("/*@css*/", css, 1).replace("/*@js*/", js, 1)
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


# --- the page and Claude ------------------------------------------------------------------

class Hub:
    """What passes between the page and an assistant driving it through the MCP server:
    events for the page (show this, a finding, a command the assistant ran), the
    assistant's findings, and what the person is looking at now."""

    KEEP = 500

    def __init__(self):
        self.cond = threading.Condition()
        self.events: List[Dict[str, Any]] = []
        self.seq = 0
        self.notes: List[Dict[str, Any]] = []
        self.state: Dict[str, Any] = {}

    def post(self, kind: str, **data: Any) -> int:
        with self.cond:
            self.seq += 1
            self.events.append({"seq": self.seq, "type": kind, "time": time.time(), **data})
            del self.events[:-self.KEEP]
            self.cond.notify_all()
            return self.seq

    def since(self, seq: int, wait: float = 0) -> Dict[str, Any]:
        with self.cond:
            if wait and self.seq <= seq:
                self.cond.wait(wait)
            return {"seq": self.seq, "events": [e for e in self.events if e["seq"] > seq]}

    def note(self, **note: Any) -> Dict[str, Any]:
        with self.cond:
            note = {"id": len(self.notes) + 1, **note}
            self.notes.append(note)
        self.post("note", note=note)
        return note

    def set_state(self, state: Dict[str, Any]) -> None:
        with self.cond:
            allowed = {"view", "thread", "thread_title", "frame", "function", "source", "address", "report",
                       "selection", "console"}
            self.state = {k: v for k, v in state.items() if k in allowed}
            self.state["at"] = time.time()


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
        self.hub = Hub()
        # A session handed in belongs to whoever opened it (the MCP server): the viewer
        # uses it but never closes or replaces it.
        self.shared = False

    # Every backend gives these.
    def crash_map(self) -> Dict[str, Any]:
        raise NotImplementedError

    def known_map(self) -> Dict[str, Any]:
        """The crash map if the triage has run, else an empty one. For answers that only
        decorate with it (thread labels, which modules are yours), so they never wait on it."""
        return self._map or {"towers": [], "system": {"modules": []}}

    def crash_map_aside(self) -> Dict[str, Any]:
        """Run the triage without holding up other questions where the backend can, for a
        window that opens the dump first and reads the triage in the background."""
        return self.crash_map()

    def threads(self) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def stack(self, thread: str, full: bool = False) -> List[Dict[str, Any]]:
        """``full``: read the whole stack again, not what the triage kept."""
        raise NotImplementedError

    def variables(self, thread: str, frame: int) -> List[str]:
        raise NotImplementedError

    def memory(self, address: int, length: int) -> Dict[str, Any]:
        raise NotImplementedError

    def describe(self, address: int, deep: bool = False) -> List[str]:
        """What an address is. Quick by default; ``deep`` adds what costs the debugger a
        walk of the whole address space (Windows ``!address``), only when asked for."""
        raise NotImplementedError

    def modules(self) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def command(self, text: str) -> str:
        raise NotImplementedError

    def registers(self, thread: str, frame: int) -> List[str]:
        raise NotImplementedError

    def disassembly(self, thread: str, frame: int) -> Dict[str, Any]:
        """{"lines": [...], "current": index of the frame's instruction or None, "note": ...}"""
        raise NotImplementedError

    # Expressions, for the Watch window and the address boxes.
    def watch(self, thread: str, frame: int, exprs: Sequence[str]) -> List[Dict[str, str]]:
        """Each expression's value in this frame: [{"expr", "value"} or {"expr", "error"}]."""
        return [{"expr": e, "error": "Watch is not available for this kind of dump."} for e in exprs]

    def address_of(self, text: str, thread: str = "", frame: int = 0) -> int:
        """An address box's text as an address: hex, or (where the debugger can) a register,
        a symbol or an expression in the selected frame."""
        return _addr(text)

    def code_at(self, address: int, count: int = 32) -> List[str]:
        """Disassembly at any address (the Disassembly window's address box)."""
        return self.console(f"u {address:x} L{max(1, min(int(count), 200)):x}").get("output", "").splitlines()

    def pointers_at(self, address: int, count: int = 32) -> List[str]:
        """Pointer-sized values with the symbol each points at, as WinDbg's dps."""
        return self.console(f"dps {address:x} L{max(1, min(int(count), 512)):x}").get("output", "").splitlines()

    # Ready-made reports: {"id", "title", "about", "run": [debugger commands]}.
    REPORTS: List[Dict[str, Any]] = []

    def reports(self) -> List[Dict[str, str]]:
        return [{k: r[k] for k in ("id", "title", "about")} for r in self.REPORTS]

    def report(self, rid: str) -> str:
        r = next((r for r in self.REPORTS if r["id"] == rid), None)
        if r is None:
            raise ValueError(f"no report {rid!r} for a {self.platform} dump")
        parts = [self.summary()] if rid == "analyze" else []
        for cmd in r["run"]:
            out = self.command(cmd)
            parts.append(out if "\n" in cmd else f"> {cmd}\n{out}")
        return "\n\n".join(p for p in parts if p)

    def summary(self) -> str:
        """The triage's own reading, ahead of the debugger's automatic analysis."""
        try:
            model = self.crash_map()
        except Exception as e:  # the debugger's analysis still runs
            return f"(the triage failed: {e})"
        clean = lambda t: re.sub(r"\*\*|`", "", t)  # noqa: E731
        lines = [f"Triage: {model.get('title', '')}"]
        for st in model.get("steps", [])[:12]:
            lines.append(f"  [{st.get('evidence', '')}] {clean(st.get('text', ''))}")
        if not model.get("steps"):
            lines += ["  " + clean(f) for f in model.get("findings", [])[:4]]
        return "\n".join(lines)

    def console(self, text: str) -> Dict[str, Any]:
        """A console line: the debugger's own command, or a WinDbg one read for this debugger."""
        return {"output": self.command(text)}

    def close(self) -> None:
        pass

    def info(self) -> Dict[str, Any]:
        from .viewer_commands import HELP
        native = {"cdb": "Any cdb command, as in WinDbg.", "kd": "Any kd command, as in WinDbg.",
                  "gdb": "gdb commands work as typed.", "drgn": "drgn Python works as typed (prog, dmesg(), "
                  "and every drgn helper are loaded)."}[self.kind]
        return {"dump": self.dump, "kind": self.kind, "platform": self.platform,
                "console": {"cdb": "cdb", "kd": "kd", "gdb": "gdb", "drgn": "drgn (Python)"}[self.kind],
                "console_help": native if self.kind in ("cdb", "kd") else HELP + "\n" + native}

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


_CDB_REPORTS = [
    {"id": "analyze", "title": "Automatic analysis", "about": "The triage, then the debugger's !analyze -v.",
     "run": ["!analyze -v"]},
    {"id": "exception", "title": "Exception and its context", "about": "The exception record, the registers "
     "and stack at the exception (.exr, .ecxr).", "run": [".exr -1", ".ecxr; r; kn 40"]},
    {"id": "stacks", "title": "Every thread's stack", "about": "Duplicates merged (!uniqstack).",
     "run": ["!uniqstack"]},
    {"id": "locks", "title": "Locks", "about": "Critical sections that are held, and who waits (!locks).",
     "run": ["!locks"]},
    {"id": "heap", "title": "Heaps", "about": "Each heap's size and state (!heap -s).", "run": ["!heap -s"]},
    {"id": "runaway", "title": "CPU time per thread", "about": "Which threads used the most time (!runaway).",
     "run": ["!runaway 7"]},
    {"id": "handles", "title": "Handles", "about": "Open handles by type, when the dump saved them (!handle).",
     "run": ["!handle 0 0"]},
    {"id": "peb", "title": "Process environment", "about": "Command line, environment, loaded modules (!peb).",
     "run": ["!peb"]},
    {"id": "target", "title": "Dump and system", "about": "Windows version, uptime, when the dump was written.",
     "run": ["vertarget", ".time"]},
]

_KD_REPORTS = [
    {"id": "analyze", "title": "Automatic analysis", "about": "The triage, then the debugger's !analyze -v.",
     "run": ["!analyze -v"]},
    {"id": "bugcheck", "title": "Bug check", "about": "The stop code and its four parameters (.bugcheck).",
     "run": [".bugcheck"]},
    {"id": "running", "title": "What each CPU was running", "about": "The thread on every processor, with "
     "its stack (!running -it).", "run": ["!running -it"]},
    {"id": "processes", "title": "Processes", "about": "Every process in the dump (!process 0 0).",
     "run": ["!process 0 0"]},
    {"id": "locks", "title": "Locks", "about": "Executive resources that are held, and who waits (!locks).",
     "run": ["!locks"]},
    {"id": "vm", "title": "Memory use", "about": "Physical memory, commit, pools (!vm).", "run": ["!vm 1"]},
    {"id": "stacks", "title": "Every thread's stack", "about": "One line per kernel thread (!stacks 2). Slow on "
     "a large dump.", "run": ["!stacks 2"]},
    {"id": "target", "title": "Dump and system", "about": "Windows version, uptime, when the dump was written.",
     "run": ["vertarget"]},
]


class WindowsBackend(Backend):
    """cdb (user-mode) or kd (kernel) over a Windows dump."""

    def __init__(self, dump, source_dirs=(), symbols=None, kernel=False, session=None, triage=None):
        super().__init__(dump, source_dirs, symbols)
        self.kernel = kernel
        self.kind = "kd" if kernel else "cdb"
        self.platform = "windows-kernel" if kernel else "windows-user"
        self.shared = session is not None
        self.session = session if session is not None else self._open()
        self._triage = triage
        self._picture: Optional[Dict[str, Any]] = None
        self._aside = None  # the triage's own debugger while it runs (crash_map_aside)
        self._lines_on = False
        self.REPORTS = _KD_REPORTS if kernel else _CDB_REPORTS

    def _open(self):
        if self.kernel:
            from .kd_session import KDSession
            return KDSession(dump_path=self.dump, symbols_path=self.symbols, timeout=600)
        from .cdb_session import CDBSession
        return CDBSession(dump_path=self.dump, symbols_path=self.symbols, timeout=600)

    def run(self, command: str, timeout: int = 600) -> List[str]:
        from .debug_session import DebuggerExitedError
        with self.lock:
            try:
                return self._run(command, timeout)
            except DebuggerExitedError:
                if self.shared:
                    raise
                # An extension can take the debugger down on a damaged dump. The dump is still
                # there: open it again, so one bad command does not end the whole viewer.
                self.close()
                self.session = self._open()
                self._lines_on = False
                try:
                    return self._run(command, timeout)
                except DebuggerExitedError:
                    self.close()
                    self.session = self._open()
                    self._lines_on = False
                    return [f"The debugger stopped while running `{command}` on this dump, twice. "
                            "It has been reopened; other commands still work."]

    def _run(self, command: str, timeout: int) -> List[str]:
        if not self._lines_on:
            self.session.send_command(".lines -e", timeout=timeout)
            self._lines_on = True
        return _clean_windows(self.session.send_command(command, timeout=timeout))

    def crash_map(self):
        if self._map is None:
            with self.lock:
                self._triage_on(self.session)
        return self._map

    def _triage_on(self, session) -> None:
        if self._map is not None:
            return
        if self.kernel:
            from . import kernel_triage
            k, report = kernel_triage.run_kernel_triage(session, 600)
            picture = kernel_triage.picture(k, report)
            model = crash_map.build_picture_model(picture, source_dirs=self.source_dirs)
            self._picture = picture
        else:
            triage = self._triage
            if triage is None:
                triage = tt.run_triage(session, 600)
            model = crash_map.build_model(triage, source_dirs=self.source_dirs)
            self._triage = triage
        self._map = model

    def crash_map_aside(self):
        """The triage on a second debugger of its own over the same dump. It reads every
        thread's stack and runs the analysis, which on a full dump takes minutes while symbols
        download; on the main debugger that would hold every click until it finished. The
        main debugger stays free for what the person asks, as WinDbg is right after opening."""
        if self._map is not None or self.shared or self._triage is not None:
            return self.crash_map()
        session = self._aside = self._open()
        try:
            self._triage_on(session)
        finally:
            self._aside = None
            try:
                session.shutdown()
            except Exception:
                pass
        return self._map

    def threads(self):
        if self.kernel:
            # A kernel dump has thousands of threads; the ones the triage read, then any
            # thread the person types an address for.
            out = [{"id": "fault", "title": "faulting stack (kn)", "label": "the CPU that stopped"}]
            for tw in self.known_map()["towers"]:
                m = re.search(r"thread ([0-9a-f`]+)", tw["title"], re.I)
                if m:
                    out.append({"id": m.group(1), "title": tw["title"], "label": tw["label"]})
            return out
        # Labels from the triage once it has run; before that the plain thread list, with the
        # debugger's current thread (the one the dump stopped on) as the event.
        model = self.known_map()
        triaged = self._map is not None
        label = {n: tw for tw in model["towers"] for n in tw["threads"]}
        out = []
        for t in tt.parse_threads(self.run("~")):
            tw = label.get(t.index)
            out.append({"id": str(t.index), "title": f"thread {t.index}" + (f" ({t.name})" if t.name else ""),
                        "label": tw["label"] if tw else "", "tid": t.tid,
                        "top": next((f["short"] for f in tw["frames"] if f.get("user")), tw["frames"][0]["short"]
                                    if tw and tw["frames"] else "") if tw else "",
                        "event": bool(tw and tw["event"] and t.index in tw["threads"][:1]) if triaged
                        else t.current})
        return out

    def _stack_command(self, thread: str) -> str:
        if self.kernel:
            if thread == "fault":
                return f".cxr; kn {MAX_FRAMES}"
            return f".thread /p /r {_addr(thread):x}; kn {MAX_FRAMES}"
        return f"~{int(thread)}kn {MAX_FRAMES}"

    def _triage_stack(self, thread: str) -> Optional[List[Any]]:
        """The stack the triage already read for this thread (``~N kn``), so a click on a
        thread answers at once instead of waiting on the debugger again."""
        if self.kernel or not isinstance(self._triage, tt.Triage):
            return None
        try:
            index = int(thread)
        except ValueError:
            return None
        for group in self._triage.groups:
            for t in group.threads:
                if t.index == index:
                    return list(t.detail or group.detail) or None
        return None

    def stack(self, thread, full=False):
        frames = None if full else self._triage_stack(thread)
        partial = frames is not None and len(frames) >= tt.STACK_DEPTH
        if frames is None:
            frames = tt.parse_frames(self.run(self._stack_command(thread)))
        yours = {m["name"].lower() for m in self.known_map().get("system", {}).get("modules", [])
                 if m["kind"] == "yours"}
        return [{"n": f.number, "name": f.site or f.name, "function": f.name, "source": f.source,
                 "module": f.name.split("!", 1)[0] if "!" in f.name else None,
                 "user": "!" in f.name and f.name.split("!", 1)[0].lower() in yours,
                 **({"more": True} if partial and f is frames[-1] else {})} for f in frames]

    def variables(self, thread, frame):
        return tt.parse_variables(self.run(f"{self._switch(thread)}.frame 0n{int(frame)}; dv /t /v"))

    def _switch(self, thread: str) -> str:
        if self.kernel:
            return ".cxr; " if thread == "fault" else f".thread /p /r {_addr(thread):x}; "
        return f"~{int(thread)}s; "

    def _scope(self, thread: str, frame: int) -> str:
        return f"{self._switch(thread)}.frame 0n{int(frame)}; " if thread != "" else ""

    def watch(self, thread, frame, exprs):
        out = []
        with self.lock:
            for e in exprs:
                e = str(e).strip()
                if not e or ";" in e:
                    out.append({"expr": e, "error": "One expression, without ;"})
                    continue
                if thread != "":
                    self.run(self._scope(thread, frame).rstrip("; "))  # select the frame, then ask
                text = "\n".join(self.run(f"dx -r1 {e}")).strip()
                bad = re.search(r"^Error:\s*(.*)$", text, re.M)
                out.append({"expr": e, "error": bad.group(1)} if bad else {"expr": e, "value": text})
        return out

    def address_of(self, text, thread="", frame=0):
        text = str(text).strip()
        if _HEX.match(text):
            return _addr(text)
        if ";" in text:
            raise ValueError(f"not an address: {text!r}")
        with self.lock:
            if thread != "":
                self.run(self._scope(thread, frame).rstrip("; "))
            lines = self.run(f"? {text}")
        m = next((re.match(r"^Evaluate expression: -?\d+ = ([0-9a-f`]+)", line) for line in lines
                  if line.startswith("Evaluate expression")), None)
        if not m:
            raise ValueError(f"{text}: " + (" ".join(lines).strip() or "the debugger could not evaluate it"))
        return _addr(m.group(1))

    def code_at(self, address, count=32):
        return [line for line in self.run(f"u {address:x} L{max(1, min(int(count), 200)):x}") if line.strip()]

    def pointers_at(self, address, count=32):
        return [line for line in self.run(f"dps {address:x} L{max(1, min(int(count), 512)):x}") if line.strip()]

    def registers(self, thread, frame):
        lines = self.run(f"{self._switch(thread)}.frame /r 0n{int(frame)}")
        # .frame prints the frame line first, then the registers as WinDbg's `r` does.
        return [line for line in lines if re.match(r"^\s*[a-z][a-z0-9]{0,4}=[0-9a-f]", line)]

    def disassembly(self, thread, frame):
        lines = self.run(f"{self._switch(thread)}.frame 0n{int(frame)}; ? @$scopeip; "
                         f"ub @$scopeip L10; u @$scopeip L10")
        ip = None
        out: List[str] = []
        for line in lines:
            m = re.match(r"^Evaluate expression: \S+ = ([0-9a-f`]+)", line)
            if m:
                ip = m.group(1).replace("`", "").lstrip("0")
                continue
            if re.match(r"^[0-9a-f`]{8,17} [0-9a-f]+\s", line) or re.match(r"^\S+!\S+(\+0x[0-9a-f]+)?:$", line) \
                    or re.match(r"^\S+ \[.*@ \d+\]:$", line):
                out.append(line)
        current = next((i for i, line in enumerate(out)
                        if ip and line.split(" ", 1)[0].replace("`", "").lstrip("0") == ip), None)
        return {"lines": out, "current": current,
                "note": "" if int(frame) == 0 else "Highlighted: where the call returns to. The call is the line above."}

    def memory(self, address, length):
        from .code_refs import _db_bytes
        length = max(1, min(int(length), MAX_MEMORY))
        data = _db_bytes(self.run(f"db {address:x} L{length:x}"))
        return _rows(data, address)

    def describe(self, address, deep=False):
        # ln and lm answer at once. !address builds a map of the whole address space on its
        # first use, which on a full dump takes a minute or more, so it waits to be asked
        # (Memory's Region button, or `what` at the prompt); !pool and !pte the same.
        out = [line for line in self.run(f"ln {address:x}") if line.strip()][:4]
        mod = [line for line in self.run(f"lm a {address:x}") if re.match(r"^[0-9a-f`]{8,17}\s", line.strip(), re.I)]
        out += [f"in module {line.split()[2]}" for line in mod[:1] if len(line.split()) > 2]
        if not deep:
            return out or ["Not in any module: stack, heap or other data. Region tells which."]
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
        kinds = {m["name"].lower(): m["kind"] for m in self.known_map().get("system", {}).get("modules", [])}
        for m in out:
            m["kind"] = kinds.get(m["name"].lower(), "yours" if "private" in m["symbols"].lower() else "system")
        return out

    def command(self, text):
        return "\n".join(self.run(text))

    def close(self):
        if self.shared:
            return
        for session in (self._aside, self.session):  # a triage still running stops with the dump
            if session is not None:
                try:
                    session.shutdown()
                except Exception:
                    pass


class GdbBackend(Backend):
    kind = "gdb"
    platform = "linux-core"

    def __init__(self, dump, source_dirs=(), symbols=None, executable=None, session=None):
        super().__init__(dump, source_dirs, symbols)
        from .gdb_session import GDBSession
        self.shared = session is not None
        self.session = session if session is not None else \
            GDBSession(dump, executable=executable, solib_search_path=symbols, timeout=600)

    REPORTS = [
        {"id": "analyze", "title": "Automatic analysis", "about": "The triage, then the signal, the faulting "
         "instruction and the stack.", "run": ["p $_siginfo", "x/i $pc", "bt 30"]},
        {"id": "stacks", "title": "Every thread's stack", "about": "thread apply all bt.",
         "run": ["thread apply all bt"]},
        {"id": "registers", "title": "Registers", "about": "Of the thread that stopped.", "run": ["info registers"]},
        {"id": "mappings", "title": "Memory map", "about": "Every mapping the core describes, with its file.",
         "run": ["info proc mappings"]},
        {"id": "libraries", "title": "Shared libraries", "about": "Where each loaded, and whether its symbols "
         "were found.", "run": ["info sharedlibrary"]},
        {"id": "target", "title": "Process", "about": "The program, its command line and auxiliary vector.",
         "run": ["info proc", "info auxv"]},
    ]

    def run(self, command, timeout=600):
        with self.lock:
            if not getattr(self, "_flavor", False):
                # WinDbg shows Intel syntax; so do we.
                self.session.send_command("set disassembly-flavor intel", timeout)
                self._flavor = True
                # The thread the core stopped on, before any view switches away from it.
                now = " ".join(self.session.send_command("thread", timeout))
                m = re.search(r"Current thread is (\d+)", now)
                self._stopped = m.group(1) if m else "1"
            return self.session.send_command(command, timeout)

    def report(self, rid):
        with self.lock:
            self.run("frame 0")  # sets up _stopped on first use
            self.run(f"thread {self._stopped}")
            self.run("frame 0")
            return super().report(rid)

    def _select(self, thread, frame):
        self.run(f"thread {int(thread)}")
        self.run(f"frame {int(frame)}")

    def watch(self, thread, frame, exprs):
        out = []
        with self.lock:
            if thread != "":
                self._select(thread, frame)
            for e in exprs:
                e = re.sub(r"@\$?(\w+)", r"$\1", str(e).strip())  # WinDbg's @rsp is gdb's $rsp
                if not e or re.search(r"[;\n]|\b(call|set|shell)\b|(?<![=!<>])=(?!=)", e):
                    out.append({"expr": e, "error": "Only an expression to read: no calls or assignments."})
                    continue
                text = "\n".join(self.run(f"print {e}")).strip()
                if re.match(r"^(No symbol|Cannot access|A syntax error|There is no member)", text):
                    out.append({"expr": e, "error": text})
                else:
                    out.append({"expr": e, "value": re.sub(r"^\$\d+ = ", "", text)})
        return out

    def address_of(self, text, thread="", frame=0):
        text = str(text).strip()
        if _HEX.match(text):
            return _addr(text)
        e = re.sub(r"@\$?(\w+)", r"$\1", text)
        if re.search(r"[;\n]|\b(call|set|shell)\b|(?<![=!<>])=(?!=)", e):
            raise ValueError(f"not an address: {text!r}")
        with self.lock:
            if thread != "":
                self._select(thread, frame)
            got = " ".join(self.run(f"p/x (unsigned long)({e})"))
        m = re.search(r"= (0x[0-9a-f]+)", got)
        if not m:
            raise ValueError(f"{text}: {got.strip() or 'gdb could not evaluate it'}")
        return int(m.group(1), 16)

    def registers(self, thread, frame):
        with self.lock:
            self._select(thread, frame)
            return [line for line in self.run("info registers") if line.strip()]

    def disassembly(self, thread, frame):
        with self.lock:
            self._select(thread, frame)
            lines = [line for line in self.run("disassemble") if line.strip()]
            if not any(line.startswith("=>") for line in lines):
                lines = [line for line in self.run("x/16i $pc") if line.strip()]
        lines = [line for line in lines if not line.startswith(("Dump of assembler", "End of assembler"))]
        current = next((i for i, line in enumerate(lines) if line.startswith("=>")), None)
        if current is not None and len(lines) > 40:  # a window around the instruction, not a whole function
            lo = max(0, current - 16)
            lines, current = lines[lo:current + 16], current - lo
        return {"lines": lines, "current": current,
                "note": "" if int(frame) == 0 else "Highlighted: where the call returns to. The call is the line above."}

    def console(self, text):
        from . import viewer_commands as vc
        req = vc.parse(text)
        if req is None:
            if re.match(r"^\s*(!|shell\b|pipe\b|\|)", text):
                return {"output": "No WinDbg command by that name is known here, and gdb would run it as a "
                                  "shell command, so it was not run."}
            return {"output": self.command(text)}
        if req.verb == "live_only":
            return {"output": vc.LIVE_ONLY}
        if req.verb == "report":
            try:
                return {"output": self.report(req.text), "ran": f"report: {req.text}"}
            except ValueError:
                return {"output": f"A Linux core has nothing like {text.split()[0]}. Reports here: " +
                                  ", ".join(r["id"] for r in self.REPORTS)}
        if req.verb == "address":
            target = req.address
            if not _HEX.match(target):  # $rsp, a symbol: let gdb work out the value
                m = re.search(r"= (0x[0-9a-f]+)", " ".join(self.command(f"p/x (unsigned long)({target})").split()))
                if not m:
                    return {"output": f"Could not read {target} as an address."}
                target = m.group(1)
            return {"output": "\n".join(self.describe(_addr(target), deep=True)), "ran": f"what {target} is"}
        cmds = vc.to_gdb(req)
        return {"output": "\n".join(self.command(c) for c in cmds), "ran": "; ".join(cmds)}

    def crash_map(self):
        if self._map is None:
            with self.lock:
                picture = self.session.triage_picture(600)
            self._map = crash_map.build_picture_model(picture, source_dirs=self.source_dirs)
        return self._map

    def threads(self):
        # Labels from the triage once it has run; before that the plain thread list, with the
        # debugger's current thread (the one the dump stopped on) as the event.
        model = self.known_map()
        triaged = self._map is not None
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
                        "event": bool(tw and tw["event"]) if triaged else m.group(1) == "*"})
        return out

    def stack(self, thread, full=False):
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

    def describe(self, address, deep=False):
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
        if not self.shared:
            self.session.shutdown()


class DrgnBackend(Backend):
    kind = "drgn"
    platform = "linux-kernel"

    def __init__(self, dump, source_dirs=(), symbols=None, vmlinux=None, session=None):
        super().__init__(dump, source_dirs, symbols)
        from .vmcore_triage import VmcoreSession
        self.shared = session is not None
        self.session = session if session is not None else VmcoreSession(dump, vmlinux)
        self.prog = self.session.prog

    def crash_map(self):
        if self._map is None:
            with self.lock:
                picture = self.session.picture()
            self._map = crash_map.build_picture_model(picture, source_dirs=self.source_dirs)
        return self._map

    def threads(self):
        from drgn.helpers.linux.pid import for_each_task
        model = self.known_map()  # labels once the triage has run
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

    def stack(self, thread, full=False):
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

    def describe(self, address, deep=False):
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

    REPORTS = [
        {"id": "analyze", "title": "Automatic analysis", "about": "The triage, then the end of the kernel log "
         "and the stack of the task that panicked.",
         "run": ["print(dmesg(60))", "print(prog.crashed_thread().stack_trace())"]},
        {"id": "log", "title": "Kernel log", "about": "dmesg, the last 400 lines.", "run": ["print(dmesg(400))"]},
        {"id": "running", "title": "What each CPU was running", "about": "The task on every processor.",
         "run": ["for c in for_each_online_cpu(prog):\n    t = cpu_curr(prog, c)\n"
                 "    print(f'CPU {c}: {t.comm.string_().decode()} (pid {t.pid.value_()})')"]},
        {"id": "blocked", "title": "Blocked tasks", "about": "Tasks in uninterruptible sleep (D), with their "
         "stacks: where hangs show.",
         "run": ["for t in for_each_task(prog):\n    if task_state_to_char(t) == 'D':\n"
                 "        print(f'{t.comm.string_().decode()} (pid {t.pid.value_()})')\n"
                 "        print(prog.stack_trace(t))\n        print()"]},
        {"id": "processes", "title": "Processes", "about": "Every task: pid, state, name.",
         "run": ["for t in for_each_task(prog):\n"
                 "    print(f'{t.pid.value_():>7}  {task_state_to_char(t)}  {t.comm.string_().decode()}')"]},
        {"id": "target", "title": "Kernel", "about": "Release and machine (uname).",
         "run": ["u = prog['init_uts_ns'].name\n"
                 "print(u.sysname.string_().decode(), u.release.string_().decode(), u.version.string_().decode(),"
                 " u.machine.string_().decode())"]},
    ]

    def _frame_of(self, thread, frame):
        return self.prog.stack_trace(int(thread))[int(frame)]

    def watch(self, thread, frame, exprs):
        out = []
        with self.lock:
            f = self._frame_of(thread, frame) if thread != "" else None
            for e in exprs:
                e = str(e).strip()
                try:
                    if not re.match(r"^[A-Za-z_]\w*$", e):
                        raise ValueError("a local or global variable name")
                    try:
                        value = f[e] if f is not None else self.prog[e]
                    except (KeyError, LookupError):
                        value = self.prog[e]
                    out.append({"expr": e, "value": value.format_(dereference=False, symbolize=True)[:4000]})
                except Exception as err:
                    out.append({"expr": e, "error": f"{type(err).__name__}: {err}"})
        return out

    def address_of(self, text, thread="", frame=0):
        text = str(text).strip()
        if _HEX.match(text):
            return _addr(text)
        with self.lock:
            m = re.match(r"^@?\$?(\w+)$", text)
            if m and thread != "":
                regs = self._frame_of(thread, frame).registers()
                if m.group(1) in regs:
                    return int(regs[m.group(1)])
            try:
                return int(self.prog.symbol(text).address)
            except Exception:
                raise ValueError(f"{text}: not an address, register or symbol") from None

    def registers(self, thread, frame):
        with self.lock:
            regs = self._frame_of(thread, frame).registers()
        return [f"{name:<8} 0x{value:016x}" for name, value in regs.items()]

    def _objdump(self, start: int, data: bytes) -> List[str]:
        import shutil
        import subprocess
        import tempfile
        tool = shutil.which("objdump")
        if not tool:
            return ["Disassembly needs objdump (binutils) on this machine."]
        arch = str(self.prog.platform.arch).rsplit(".", 1)[-1]
        machine = {"X86_64": ["-m", "i386:x86-64", "-M", "intel"], "I386": ["-m", "i386", "-M", "intel"],
                   "AARCH64": ["-m", "aarch64"], "PPC64": ["-m", "powerpc:common64"],
                   "S390X": ["-m", "s390:64-bit"], "RISCV64": ["-m", "riscv:rv64"]}.get(arch)
        if not machine:
            return [f"No disassembler set up for {arch}."]
        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
            f.write(data)
            name = f.name
        try:
            out = subprocess.run([tool, "-D", "-b", "binary", *machine, f"--adjust-vma=0x{start:x}", name],
                                 capture_output=True, text=True, timeout=60).stdout
        finally:
            os.unlink(name)
        return [line.rstrip() for line in out.splitlines() if re.match(r"^\s*[0-9a-f]+:\t", line)]

    def _disassemble(self, pc: int, before: int = 16, after: int = 16):
        """Instructions around pc, read from the dump's memory and decoded from the function's start."""
        start = pc
        title = f"0x{pc:x}"
        try:
            sym = self.prog.symbol(pc)
            start = sym.address if pc - sym.address < 65536 else pc
            title = f"{sym.name}+0x{pc - sym.address:x}"
        except LookupError:
            pass
        data = bytearray()
        pos = start
        while pos < pc + 128:
            chunk = min(pc + 128 - pos, 4096 - (pos % 4096))
            try:
                data += self.prog.read(pos, chunk)
            except Exception:
                break
            pos += chunk
        lines = self._objdump(start, bytes(data)) if data else ["The dump has no bytes at this address."]
        current = next((i for i, line in enumerate(lines) if re.match(rf"^\s*{pc:x}:", line)), None)
        if current is not None:
            lo = max(0, current - before)
            lines, current = lines[lo:current + after], current - lo
        return [f"{title}:"] + lines, (current + 1 if current is not None else None)

    def disassembly(self, thread, frame):
        with self.lock:
            f = self._frame_of(thread, frame)
            lines, current = self._disassemble(f.pc)
        return {"lines": lines, "current": current,
                "note": "" if int(frame) == 0 or f.interrupted else
                "Highlighted: where the call returns to. The call is the line above."}

    # -- WinDbg commands in the console, answered with drgn --
    _pid: Optional[int] = None
    _frame_n = 0

    def _current(self) -> int:
        if self._pid is None:
            self._pid = int(self.prog.crashed_thread().tid)
        return self._pid

    def _value(self, expr: str) -> int:
        expr = expr.strip()
        if re.match(r"^\$(pc|rip|ip)$", expr):
            return int(self._frame_of(self._current(), self._frame_n).pc)
        m = re.match(r"^\$(\w+)$", expr)
        if m:
            return int(self._frame_of(self._current(), self._frame_n).register(m.group(1)))
        if re.match(r"^0x[0-9a-fA-F]+$", expr):
            return int(expr, 16)
        return int(self.prog.symbol(expr).address)

    def _expr(self, text: str):
        """A C-like expression (`init_task.comm`, `p->next`) as a drgn Object."""
        py = re.sub(r"^([A-Za-z_]\w*)", r"prog['\1']", text.strip()).replace("->", ".")
        return eval(py, {"prog": self.prog})  # noqa: S307 - the person's own console

    def console(self, text):
        from . import viewer_commands as vc
        req = vc.parse(text)
        if req is None:
            return {"output": self.command(text)}
        try:
            with self.lock:
                return {"output": self._answer(req, text), "ran": f"drgn: {req.verb}"}
        except Exception as e:
            return {"output": f"{type(e).__name__}: {e}"}

    def _answer(self, req, text) -> str:
        from . import viewer_commands as vc
        v = req.verb
        if v == "live_only":
            return vc.LIVE_ONLY
        if v == "report":
            try:
                return self.report(req.text)
            except ValueError:
                return (f"A Linux vmcore has nothing like {text.split()[0]}. Reports here: " +
                        ", ".join(r["id"] for r in self.REPORTS))
        if v in ("stack", "all_stacks"):
            pids = [int(t["id"]) for t in self.threads()] if v == "all_stacks" else \
                [int(req.thread) if req.thread else self._current()]
            out = []
            for pid in pids:
                trace = self.prog.stack_trace(pid)
                frames = str(trace).splitlines()[: req.count or MAX_FRAMES]
                out.append((f"pid {pid}:\n" if v == "all_stacks" else "") + "\n".join(frames))
            return "\n\n".join(out)
        if v == "threads":
            return "\n".join(f"{t['id']:>7}  {t['title']}  {t['label']}" for t in self.threads())
        if v == "switch":
            self._pid, self._frame_n = int(req.thread), 0
            return str(self.prog.stack_trace(self._pid)).splitlines()[0]
        if v == "frame":
            self._frame_n = int(req.count)
            return str(self.prog.stack_trace(self._current())).splitlines()[self._frame_n]
        if v == "regs":
            lines = self.registers(self._current(), self._frame_n)
            return "\n".join(l for l in lines if not req.names or l.split()[0] in req.names)
        if v == "locals":
            return "\n".join(self.variables(self._current(), self._frame_n))
        if v in ("disasm", "disasm_func"):
            pc = self._value(req.address) if req.address else self._value("$pc")
            lines, _ = self._disassemble(pc, before=16 if req.full else 0, after=req.count or 10) \
                if v == "disasm" else self._disassemble(pc, before=4096, after=4096)
            return "\n".join(lines)
        if v == "dump":
            return self._dump(req)
        if v == "type":
            if req.address:
                return drgn_object(self.prog, req.text, int(req.address, 16)).format_()
            return str(self.prog.type(req.text))
        if v == "eval":
            value = self._expr(req.text)
            return hex(value.value_()) if req.unit == "x" else value.format_()
        if v == "modules":
            return "\n".join(f"{m['start']:>20}  {m['name']}" for m in self.modules()
                             if not req.text or req.text in m["name"])
        if v in ("symbol", "address"):
            return "\n".join(self.describe(self._value(req.address), deep=True))
        if v == "find_symbols":
            import fnmatch
            names = sorted({s.name for s in self.prog.symbols() if fnmatch.fnmatch(s.name, req.text)})
            return "\n".join(names[:200]) + (f"\n... and {len(names) - 200} more" if len(names) > 200 else "")
        if v == "search":
            return "Searching memory is not available on a vmcore here."
        return "Not available on a Linux vmcore."

    def _dump(self, req) -> str:
        unit = req.unit
        addr = self._value(req.address) if req.address else self._value("$sp")
        if unit in ("a", "u"):
            raw = self.memory(addr, 512)["bytes"]
            data = bytes.fromhex(raw)
            text = data.decode("utf-16-le", "replace") if unit == "u" else data.decode("latin-1")
            return f"{addr:016x}  \"{text.split(chr(0))[0]}\""
        size = {"b": 1, "w": 2, "d": 4, "c": 4, "q": 8, "p": 8, "ps": 8, "qs": 8, "ds": 4}[unit]
        count = req.count or {1: 128, 2: 64, 4: 32, 8: 16}[size]
        data = bytes.fromhex(self.memory(addr, min(count * size, MAX_MEMORY))["bytes"])
        out = []
        if unit in ("ps", "qs", "ds"):
            for i in range(0, len(data) - size + 1, size):
                value = int.from_bytes(data[i:i + size], "little")
                try:
                    sym = self.prog.symbol(value)
                    name = f"  {sym.name}+0x{value - sym.address:x}"
                except (LookupError, OverflowError):
                    name = ""
                out.append(f"{addr + i:016x}  {value:0{size * 2}x}{name}")
            return "\n".join(out)
        for row in range(0, len(data), 16):
            chunk = data[row:row + 16]
            words = [int.from_bytes(chunk[i:i + size], "little") for i in range(0, len(chunk) - size + 1, size)]
            hexes = " ".join(f"{w:0{size * 2}x}" for w in words)
            text = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk) if size == 1 else ""
            out.append(f"{addr + row:016x}  {hexes:<48}  {text}".rstrip())
        return "\n".join(out)


def drgn_object(prog, type_name: str, address: int):
    import drgn
    return drgn.Object(prog, prog.type(type_name), address=address)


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


MS_SYMBOLS = "https://msdl.microsoft.com/download/symbols"


def windows_symbols(symbols: Optional[str]) -> str:
    """The person's symbol folders, then Microsoft's symbol server through a local cache,
    unless they already named a server or set _NT_SYMBOL_PATH. Without Windows' own
    symbols the stacks through ntdll and nt are guesses."""
    given = [p for p in (symbols or "").split(";") if p]
    if any(p.lower().startswith(("srv*", "symsrv*", "cache*")) for p in given) or os.environ.get("_NT_SYMBOL_PATH"):
        return ";".join(given)
    cache = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "mcp-windbg" / "symbols"
    return ";".join(given + [f"srv*{cache}*{MS_SYMBOLS}"])


def open_backend(dump: str, kind: Optional[str] = None, source_dirs: Sequence[str] = (),
                 symbols: Optional[str] = None, executable: Optional[str] = None,
                 vmlinux: Optional[str] = None) -> Backend:
    kind = kind or detect(dump)
    if kind in ("cdb", "kd"):
        return WindowsBackend(dump, source_dirs, windows_symbols(symbols), kernel=kind == "kd")
    if kind == "gdb":
        return GdbBackend(dump, source_dirs, symbols, executable)
    if kind == "drgn":
        return DrgnBackend(dump, source_dirs, symbols, vmlinux)
    raise ValueError(f"unknown kind {kind}")


# --- the workspace -----------------------------------------------------------------------

DUMP_SUFFIXES = (".dmp", ".mdmp", ".hdmp", ".core")
DUMP_PREFIXES = ("core", "vmcore")


def _looks_like_dump(name: str) -> bool:
    low = name.lower()
    return low.endswith(DUMP_SUFFIXES) or low.startswith(DUMP_PREFIXES)


def _recent_file() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "crashwhy" / "recent.json"


class Workspace:
    """What the page has open: no dump, or one :class:`Backend`. The page opens, closes and
    swaps dumps through it (File > Open), so the viewer can start empty, as a debugger does.

    A workspace made for a session the MCP server owns is ``fixed``: the page shows that
    dump and cannot close it or open another one over it."""

    KEEP_RECENT = 12

    def __init__(self, backend: Optional[Backend] = None, fixed: bool = False, opener=None,
                 recent_file: Optional[Path] = None, options: Optional[Dict[str, Any]] = None):
        self.backend = backend
        self.fixed = fixed
        self.opener = opener or open_backend
        self.recent_file = recent_file or _recent_file()
        self.lock = threading.Lock()
        self.opening: Optional[str] = None
        self.generation = 0
        if backend is not None and not fixed:
            # What it was opened with (kind, source, symbols...), so Recent reopens it the same way.
            self._remember(backend.dump, **(options or {}))

    def require(self) -> Backend:
        if self.backend is None:
            raise LookupError("No dump is open. Use File > Open to pick one.")
        return self.backend

    def recent(self) -> List[Dict[str, Any]]:
        try:
            items = json.loads(self.recent_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        out = []
        for item in items if isinstance(items, list) else []:
            if isinstance(item, dict) and isinstance(item.get("path"), str):
                out.append({**item, "exists": os.path.isfile(item["path"])})
        return out

    def _remember(self, path: str, **options: Any) -> None:
        path = str(Path(path).resolve())
        items = [r for r in self.recent() if r.get("path") != path]
        items.insert(0, {"path": path, "opened": time.time(),
                         **{k: v for k, v in options.items() if v}})
        try:
            self.recent_file.parent.mkdir(parents=True, exist_ok=True)
            self.recent_file.write_text(json.dumps([{k: v for k, v in r.items() if k != "exists"}
                                                    for r in items[:self.KEEP_RECENT]], indent=1), encoding="utf-8")
        except OSError:
            pass  # a read-only profile only loses the recent list

    def open(self, path: str, kind: Optional[str] = None, source_dirs: Sequence[str] = (),
             symbols: Optional[str] = None, executable: Optional[str] = None,
             vmlinux: Optional[str] = None, triage: bool = True) -> Backend:
        """Open a dump. ``triage=False`` returns once the debugger has the dump loaded, as
        WinDbg does; the caller reads the triage later (``crash_map_aside``)."""
        if self.fixed:
            raise PermissionError("This page shows a session the assistant opened; open other dumps in a new viewer.")
        path = str(path or "").strip().strip('"')
        if not path or not os.path.isfile(path):
            raise FileNotFoundError(f"No such file: {path or '(empty)'}")
        source_dirs = [d for d in source_dirs if d]
        with self.lock:
            self.opening = path
            try:
                try:
                    backend = self.opener(path, kind or None, source_dirs, symbols or None, executable or None,
                                          vmlinux or None)
                except Exception as e:
                    if re.search(r"could not find (cdb|kd)", str(e), re.I):
                        from .debugger_setup import INSTALL_HINT
                        raise RuntimeError(f"{e}\n{INSTALL_HINT}") from e
                    raise
                if triage:
                    try:
                        backend.crash_map()  # the first read: symbols, the triage; fail here, not on the page
                    except Exception:
                        backend.close()
                        raise
            finally:
                self.opening = None
            old, self.backend = self.backend, backend
            self.generation += 1
        if old is not None:
            old.close()
        self._remember(path, kind=kind, source_dirs=source_dirs, symbols=symbols, executable=executable,
                       vmlinux=vmlinux)
        return backend

    def close(self) -> None:
        if self.fixed:
            raise PermissionError("This page shows a session the assistant opened; close it from the assistant.")
        with self.lock:
            old, self.backend = self.backend, None
            self.generation += 1
        if old is not None:
            old.close()

    def _notes_file(self) -> Path:
        return self.recent_file.with_name("notes.json")

    def _all_notes(self) -> Dict[str, str]:
        try:
            data = json.loads(self._notes_file().read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def user_notes(self) -> str:
        """The person's own notes on the open dump (the Notes pane), kept across runs."""
        b = self.require()
        return str(self._all_notes().get(str(Path(b.dump).resolve()), ""))

    def save_user_notes(self, text: str) -> None:
        b = self.require()
        notes = self._all_notes()
        key = str(Path(b.dump).resolve())
        if text.strip():
            notes[key] = text[:200_000]
        else:
            notes.pop(key, None)
        self._notes_file().parent.mkdir(parents=True, exist_ok=True)
        self._notes_file().write_text(json.dumps(notes, indent=1), encoding="utf-8")

    def prefs(self) -> Dict[str, Any]:
        """The page's own settings (layout, theme), kept across runs: the page's port, and so
        its browser storage, changes every run."""
        try:
            data = json.loads(self.recent_file.with_name("prefs.json").read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def save_prefs(self, prefs: Dict[str, Any]) -> None:
        text = json.dumps(prefs)
        if len(text) > 100_000:
            raise ValueError("settings too large")
        try:
            self.recent_file.parent.mkdir(parents=True, exist_ok=True)
            self.recent_file.with_name("prefs.json").write_text(text, encoding="utf-8")
        except OSError:
            pass

    def info(self) -> Dict[str, Any]:
        base = {"open": self.backend is not None, "can_open": not self.fixed, "generation": self.generation,
                "native_picker": os.name == "nt"}
        if self.backend is None:
            return {**base, "recent": self.recent(), "opening": self.opening}
        return {**base, **self.backend.info()}

    @staticmethod
    def browse(folder: str = "") -> Dict[str, Any]:
        """A folder's subfolders and files, for the page's own Open dialog: names and sizes
        only, never contents. Dumps are flagged so the dialog can show them first."""
        here = Path(folder).expanduser() if folder else Path.home()
        here = here.resolve()
        if not here.is_dir():
            raise FileNotFoundError(f"No such folder: {here}")
        entries = []
        try:
            children = list(here.iterdir())
        except OSError as e:
            raise PermissionError(f"Cannot read {here}: {e.strerror or e}") from None
        for child in children:
            if child.name.startswith("."):
                continue
            try:
                is_dir = child.is_dir()
                size = 0 if is_dir else child.stat().st_size
            except OSError:
                continue
            entries.append({"name": child.name, "dir": is_dir, "size": size,
                            "dump": not is_dir and _looks_like_dump(child.name)})
        entries.sort(key=lambda e: (not e["dir"], not e["dump"], e["name"].lower()))
        roots: List[str] = []
        if os.name == "nt":
            roots = [f"{d}:\\" for d in string.ascii_uppercase if os.path.isdir(f"{d}:\\")]
        parent = str(here.parent) if here.parent != here else None
        return {"dir": str(here), "parent": parent, "sep": os.sep, "entries": entries[:2000], "roots": roots,
                "home": str(Path.home())}


# --- HTTP -------------------------------------------------------------------------------

class _Handler(http.server.BaseHTTPRequestHandler):
    workspace: Workspace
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
        ws = self.workspace
        try:
            # What works with no dump open: the page, the workspace and File > Open.
            if url.path == "/":
                html = page_html().replace("__TOKEN__", self.token)
                return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            if url.path == "/api/info":
                return self._json(ws.info())
            if url.path == "/api/prefs":
                if body is not None:
                    ws.save_prefs(body)
                    return self._json({"ok": True})
                return self._json(ws.prefs())
            if url.path == "/api/recent":
                return self._json(ws.recent())
            if url.path == "/api/browse":
                return self._json(ws.browse(arg("dir")))
            if url.path == "/api/pick" and body is not None:
                return self._json({"path": pick_dump(dialog_only=True)})
            if url.path == "/api/open" and body is not None:
                dirs = body.get("source_dirs") or []
                if isinstance(dirs, str):
                    dirs = [d.strip() for d in re.split(r"[;\n]", dirs)]
                ws.open(str(body.get("path", "")), body.get("kind"), [str(d) for d in dirs], body.get("symbols"),
                        body.get("executable"), body.get("vmlinux"))
                return self._json(ws.info())
            if url.path == "/api/close" and body is not None:
                ws.close()
                return self._json(ws.info())
            if url.path == "/api/events" and ws.backend is None:
                time.sleep(min(float(arg("wait", "0")), 25.0))
                return self._json({"seq": 0, "events": [], "generation": ws.generation})
            if url.path == "/api/notes" and ws.backend is None:
                return self._json([])
            b = ws.require()
            if url.path == "/map":
                html = crash_map.render_html(b.crash_map())
                return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            if url.path == "/api/map":
                return self._json(b.crash_map())
            if url.path == "/api/threads":
                return self._json(b.threads())
            if url.path == "/api/stack":
                if arg("full"):
                    return self._json(b.stack(arg("thread"), full=True))
                return self._json(b.stack(arg("thread")))
            if url.path == "/api/vars":
                return self._json(b.variables(arg("thread"), int(arg("frame", "0"))))
            if url.path == "/api/address":
                return self._json({"address": f"0x{b.address_of(arg('expr'), arg('thread'), int(arg('frame', '0'))):x}"})
            if url.path == "/api/watch" and body is not None:
                exprs = [str(e) for e in (body.get("exprs") or [])][:40]
                return self._json(b.watch(str(body.get("thread", "")), int(body.get("frame") or 0), exprs))
            if url.path == "/api/code":
                address = b.address_of(arg("address"), arg("thread"), int(arg("frame", "0")))
                return self._json({"address": f"0x{address:x}", "lines": b.code_at(address, int(arg("count", "32")))})
            if url.path == "/api/pointers":
                address = b.address_of(arg("address"), arg("thread"), int(arg("frame", "0")))
                return self._json({"address": f"0x{address:x}", "lines": b.pointers_at(address, int(arg("count", "32")))})
            if url.path == "/api/memory":
                address = b.address_of(arg("address"), arg("thread"), int(arg("frame", "0")))
                length = int(arg("length", "256"))
                return self._json({**b.memory(address, length), "about": b.describe(address),
                                   "marks": marks(b.crash_map().get("memory"), address, length)})
            if url.path == "/api/modules":
                return self._json(b.modules())
            if url.path == "/api/source":
                return self._json(b.source(arg("path"), int(arg("line", "1"))))
            if url.path == "/api/registers":
                return self._json(b.registers(arg("thread"), int(arg("frame", "0"))))
            if url.path == "/api/disassembly":
                return self._json(b.disassembly(arg("thread"), int(arg("frame", "0"))))
            if url.path == "/api/reports":
                return self._json(b.reports())
            if url.path == "/api/report":
                return self._json({"output": b.report(arg("id"))})
            if url.path == "/api/events":
                wait = min(float(arg("wait", "0")), 25.0)
                return self._json({**b.hub.since(int(arg("since", "0")), wait), "generation": ws.generation})
            if url.path == "/api/notes":
                return self._json(b.hub.notes)
            if url.path == "/api/usernotes":
                if body is not None:
                    ws.save_user_notes(str(body.get("text", "")))
                    return self._json({"ok": True})
                return self._json({"text": ws.user_notes()})
            if url.path == "/api/state" and body is not None:
                b.hub.set_state(body)
                return self._json({"ok": True})
            if url.path == "/api/command" and body is not None:
                return self._json(b.console(str(body.get("command", ""))))
            return self._send(404, b"not found", "text/plain")
        except LookupError as e:
            return self._json({"error": str(e), "no_dump": True}, 409)
        except Exception as e:  # the page shows the error; the server keeps serving
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)


class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # A page closed mid-reply is normal. Anything printed here would land on stderr,
        # and under the MCP server stdout carries the protocol, so stay quiet either way.
        pass


def start(backend: "Optional[Backend] | Workspace" = None, port: int = 0):
    """Start serving in a background thread: (server, url).

    A bare backend is a session someone else owns (the MCP server's), so its page cannot
    swap it for another dump. Pass a :class:`Workspace` for a page that opens its own."""
    ws = backend if isinstance(backend, Workspace) else Workspace(backend, fixed=backend is not None)
    token = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(32))
    handler = type("Handler", (_Handler,), {"workspace": ws, "token": token})
    server = _Server(("127.0.0.1", port), handler)
    server.workspace = ws
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/?t={token}"


def serve(backend: "Optional[Backend] | Workspace" = None, port: int = 0, open_browser: bool = True) -> None:
    ws = backend if isinstance(backend, Workspace) else Workspace(backend)
    server, url = start(ws, port)
    what = ws.backend.dump if ws.backend else "no dump yet (File > Open in the page)"
    print(f"Dump viewer: {what}\nOpen {url}\nCtrl+C to stop.", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        if ws.backend is not None:
            ws.backend.close()


def pick_dump(dialog_only: bool = False) -> Optional[str]:
    """The system's Open dialog on Windows, else a prompt (``dialog_only``: else None, for the page)."""
    import sys
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class OPENFILENAMEW(ctypes.Structure):
                _fields_ = [("lStructSize", wintypes.DWORD), ("hwndOwner", wintypes.HWND),
                            ("hInstance", wintypes.HINSTANCE), ("lpstrFilter", wintypes.LPCWSTR),
                            ("lpstrCustomFilter", wintypes.LPWSTR), ("nMaxCustFilter", wintypes.DWORD),
                            ("nFilterIndex", wintypes.DWORD), ("lpstrFile", wintypes.LPWSTR),
                            ("nMaxFile", wintypes.DWORD), ("lpstrFileTitle", wintypes.LPWSTR),
                            ("nMaxFileTitle", wintypes.DWORD), ("lpstrInitialDir", wintypes.LPCWSTR),
                            ("lpstrTitle", wintypes.LPCWSTR), ("Flags", wintypes.DWORD),
                            ("nFileOffset", wintypes.WORD), ("nFileExtension", wintypes.WORD),
                            ("lpstrDefExt", wintypes.LPCWSTR), ("lCustData", wintypes.LPARAM),
                            ("lpfnHook", ctypes.c_void_p), ("lpTemplateName", wintypes.LPCWSTR),
                            ("pvReserved", ctypes.c_void_p), ("dwReserved", wintypes.DWORD),
                            ("FlagsEx", wintypes.DWORD)]

            buf = ctypes.create_unicode_buffer(32768)
            ofn = OPENFILENAMEW()
            ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
            ofn.lpstrFilter = "Dumps (*.dmp;*.mdmp;*.hdmp;core*;vmcore*)\0*.dmp;*.mdmp;*.hdmp;core*;vmcore*\0All files\0*.*\0\0"
            ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
            ofn.nMaxFile = len(buf)
            ofn.lpstrTitle = "Open a dump"
            ofn.Flags = 0x00001000 | 0x00000800 | 0x00080000  # file and path must exist, explorer
            if ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
                return buf.value
            return None
        except Exception:
            pass
    if dialog_only:
        return None
    try:
        path = input("Dump to open: ").strip().strip('"')
    except EOFError:
        return None
    return path or None


def main(argv: Optional[Sequence[str]] = None) -> None:
    import argparse
    p = argparse.ArgumentParser(prog="crashwhy view", description="Open a crash dump in the browser.")
    p.add_argument("dump", nargs="?", help="A Windows .dmp (user or kernel), a Linux core, or a Linux vmcore. "
                   "Leave it out to start with an empty workspace and use File > Open in the page.")
    p.add_argument("--kind", choices=["cdb", "kd", "gdb", "drgn"], help="Override what the file is")
    p.add_argument("--source-dir", action="append", default=[], help="Folder with the source (repeatable)")
    p.add_argument("--symbols", help="Symbol path (Windows) or library folders (Linux)")
    p.add_argument("--executable", help="Linux core: the program that crashed")
    p.add_argument("--vmlinux", help="Linux vmcore: the kernel image with debug info")
    p.add_argument("--port", type=int, default=0, help="Port on 127.0.0.1 (default: any free one)")
    p.add_argument("--no-browser", action="store_true", help="Print the address instead of opening it")
    a = p.parse_args(argv)
    import sys
    if not a.dump:
        serve(Workspace(), a.port, not a.no_browser)
        return
    kind = a.kind or (detect(a.dump) if os.path.isfile(a.dump) else "")
    if kind in ("cdb", "kd") and os.name == "nt" and sys.stdin is not None and sys.stdin.isatty():
        from .debugger_setup import debugger_path, install
        if not debugger_path(kind == "kd") and not install(ask=True):
            input("\nPress Enter to close.")
            raise SystemExit(1)
    try:
        print(f"Opening {a.dump} ...", flush=True)
        backend = open_backend(a.dump, a.kind, a.source_dir, a.symbols, a.executable, a.vmlinux)
        print("Reading the dump (the first time, Windows symbols download and this can take a few minutes)...",
              flush=True)
        backend.crash_map()
    except Exception as e:
        print(f"\nCould not open the dump: {e}", flush=True)
        if kind in ("cdb", "kd") and re.search(r"could not find (cdb|kd)", str(e), re.I):
            from .debugger_setup import INSTALL_HINT
            print(INSTALL_HINT, flush=True)
        if sys.stdin is not None and sys.stdin.isatty():
            input("\nPress Enter to close.")
        raise SystemExit(1)
    options = {"kind": a.kind, "source_dirs": a.source_dir, "symbols": a.symbols, "executable": a.executable,
               "vmlinux": a.vmlinux}
    serve(Workspace(backend, options=options), a.port, not a.no_browser)
