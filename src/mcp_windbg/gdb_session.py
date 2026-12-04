"""A gdb session over a Linux core dump, driven through gdb's machine interface (MI).

cdb has no structured protocol, so its session matches a printed marker to find where a
command's output ends. gdb has one: every command is sent as ``-interpreter-exec console``
with a numeric token, and its output is complete when the ``<token>^done`` (or ``^error``)
record arrives. Console text comes back as ``~"..."`` C strings, which are decoded here.

The triage itself runs inside this gdb (see :mod:`gdb_triage`), so the session only has to
start gdb, load the program, its libraries and the core, and pass commands through.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
from typing import List, Optional

from .debug_session import DebuggerError

DEFAULT_GDB_PATHS = ["gdb", "gdb-multiarch", "/usr/bin/gdb", "/usr/local/bin/gdb"]
TRIAGE_DIR = os.path.dirname(os.path.abspath(__file__))


def _c_unquote(text: str) -> str:
    """Decode an MI C string body (without the quotes)."""
    out = []
    i = 0
    escapes = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "a": "\a", "b": "\b",
               "f": "\f", "v": "\v", "e": "\x1b"}
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            n = text[i + 1]
            if n in escapes:
                out.append(escapes[n])
                i += 2
                continue
            if n.isdigit():
                j = i + 1
                while j < len(text) and j < i + 4 and text[j] in "01234567":
                    j += 1
                out.append(chr(int(text[i + 1:j], 8)))
                i = j
                continue
        out.append(c)
        i += 1
    return "".join(out)


def _mi_quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def find_gdb(custom: Optional[str] = None) -> Optional[str]:
    custom = custom or os.environ.get("MCP_WINDBG_GDB_PATH")
    if custom:
        return custom if os.path.isfile(custom) or shutil.which(custom) else None
    for name in DEFAULT_GDB_PATHS:
        path = shutil.which(name)
        if path:
            return path
    return None


def core_mapped_files(core_path: str) -> List[str]:
    """The files a core says were mapped (its NT_FILE note), in address order."""
    import struct
    try:
        with open(core_path, "rb") as f:
            head = f.read(64)
            if head[:4] != b"\x7fELF" or head[4] != 2:
                return []
            phoff, = struct.unpack_from("<Q", head, 0x20)
            phentsize, phnum = struct.unpack_from("<HH", head, 0x36)
            f.seek(phoff)
            phdrs = f.read(phentsize * phnum)
            for i in range(phnum):
                p_type, _flags, p_offset, _v, _p, p_filesz = struct.unpack_from("<IIQQQQ", phdrs, i * phentsize)
                if p_type != 4:  # PT_NOTE
                    continue
                f.seek(p_offset)
                notes = f.read(min(p_filesz, 16 << 20))
                pos = 0
                while pos + 12 <= len(notes):
                    namesz, descsz, ntype = struct.unpack_from("<III", notes, pos)
                    pos += 12
                    pos += (namesz + 3) & ~3
                    desc = notes[pos:pos + descsz]
                    pos += (descsz + 3) & ~3
                    if ntype == 0x46494C45 and len(desc) >= 16:  # NT_FILE
                        count, _page = struct.unpack_from("<QQ", desc, 0)
                        names = desc[16 + 24 * count:].split(b"\0")
                        return [n.decode("utf-8", "replace") for n in names[:count]]
    except (OSError, struct.error):
        return []
    return []


def guess_executable(core_path: str) -> Optional[str]:
    """The program a core came from, when the caller did not say: the file named in the
    core's process info if it exists, else an executable ELF file next to the core."""
    folder = os.path.dirname(os.path.abspath(core_path))
    name = None
    try:
        with open(core_path, "rb") as f:
            head = f.read(1 << 20)  # the notes, with the program's name, come first
    except OSError:
        head = b""
    for entry in sorted(os.listdir(folder)):
        path = os.path.join(folder, entry)
        if path == os.path.abspath(core_path) or not os.path.isfile(path):
            continue
        if entry.endswith((".so",)) or ".so." in entry:
            continue
        try:
            with open(path, "rb") as f:
                magic = f.read(18)
        except OSError:
            continue
        # ET_EXEC (2) or ET_DYN (3) with an executable bit: a program or a PIE.
        if magic[:4] == b"\x7fELF" and magic[16] in (2, 3) and os.access(path, os.X_OK):
            if name is None or (head and os.path.basename(path).encode() in head):
                name = path
    if name is None:
        files = core_mapped_files(core_path)
        if files and os.path.isfile(files[0]) and ".so" not in os.path.basename(files[0]):
            name = files[0]
    return name


class GDBSession:
    """A gdb process holding one core dump."""

    is_live_session = False

    def __init__(self, core_path: str, executable: Optional[str] = None,
                 sysroot: Optional[str] = None, solib_search_path: Optional[str] = None,
                 debug_file_directory: Optional[str] = None, gdb_path: Optional[str] = None,
                 timeout: int = 120, extra_init: Optional[List[str]] = None):
        if not os.path.isfile(core_path):
            raise DebuggerError(f"Core file not found: {core_path}")
        gdb = find_gdb(gdb_path)
        if not gdb:
            raise DebuggerError(
                "gdb was not found. Install it (apt install gdb, dnf install gdb) or pass its "
                "path with --gdb-path. On Windows, run the server inside WSL to open Linux cores.")
        self.core_path = os.path.abspath(core_path)
        self.executable = executable or guess_executable(core_path)
        folder = os.path.dirname(self.core_path)
        if sysroot is None:
            for cand in ("sysroot", "rootfs"):
                if os.path.isdir(os.path.join(folder, cand)):
                    sysroot = os.path.join(folder, cand)
        self.sysroot = sysroot
        if solib_search_path is None:
            solib_search_path = folder
        self._token = 0
        self._lock = threading.Lock()
        self._lines: "queue.Queue[Optional[str]]" = queue.Queue()
        args = [gdb, "--interpreter=mi3", "-q", "-nx",
                "-iex", "set pagination off", "-iex", "set width 0", "-iex", "set height 0",
                "-iex", "set confirm off", "-iex", "set debuginfod enabled off"]
        if debug_file_directory:
            args += ["-iex", f"set debug-file-directory {debug_file_directory}"]
        self.process = subprocess.Popen(
            args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1)
        threading.Thread(target=self._pump, daemon=True).start()
        self.timeout = timeout
        self._wait_prompt(timeout)
        self.open_log: List[str] = []
        setup = []
        if sysroot:
            setup.append(f"set sysroot {sysroot}")
        if solib_search_path:
            setup.append(f"set solib-search-path {solib_search_path}")
        setup += list(extra_init or [])
        for command in setup:
            self.open_log += self.send_command(command, timeout)
        if self.executable:
            self.open_log += self.send_command(f"file {self.executable}", timeout)
        self.open_log += self.send_command(f"core-file {self.core_path}", timeout)

    # ------------------------------------------------------------------ plumbing

    def _pump(self):
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self._lines.put(line.rstrip("\n"))
        self._lines.put(None)

    def _wait_prompt(self, timeout):
        while True:
            line = self._get(timeout)
            if line.strip() == "(gdb)":
                return

    def _get(self, timeout):
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty:
            raise DebuggerError(f"gdb did not answer within {timeout}s")
        if line is None:
            raise DebuggerError("gdb exited")
        return line

    def send_command(self, command: str, timeout: Optional[int] = None) -> List[str]:
        """Run one gdb CLI command and return its console output as lines."""
        timeout = timeout or self.timeout
        with self._lock:
            if self.process.poll() is not None:
                raise DebuggerError("gdb has exited")
            self._token += 1
            token = str(self._token)
            assert self.process.stdin is not None
            self.process.stdin.write(f"{token}-interpreter-exec console {_mi_quote(command)}\n")
            self.process.stdin.flush()
            text: List[str] = []
            error = None
            while True:
                line = self._get(timeout)
                if line.startswith(("~", "@")) and line[1:2] == '"':
                    text.append(_c_unquote(line[2:-1]))
                elif line.startswith("&") and line[1:2] == '"':
                    body = _c_unquote(line[2:-1])
                    if not body.startswith(command.split()[0] if command.split() else "\0"):
                        text.append(body)
                elif line.startswith(token + "^"):
                    if line.startswith(token + "^error"):
                        msg = line.split('msg="', 1)[-1].rsplit('"', 1)[0]
                        error = _c_unquote(msg)
                    self._wait_prompt(timeout)
                    break
            output = "".join(text).splitlines()
            if error and error not in output:
                output.append(error)
            return output

    def triage(self, timeout: Optional[int] = None) -> str:
        return "\n".join(self.send_command(
            f"python import sys, importlib; sys.path.insert(0, {TRIAGE_DIR!r}); "
            "import gdb_triage; importlib.reload(gdb_triage); print(gdb_triage.triage())",
            timeout or max(self.timeout, 300)))

    def triage_picture(self, timeout: Optional[int] = None) -> dict:
        """The triage as crash map data (see :func:`gdb_triage.picture`)."""
        lines = self.send_command(
            f"python import sys, importlib; sys.path.insert(0, {TRIAGE_DIR!r}); "
            "import gdb_triage; importlib.reload(gdb_triage); print(gdb_triage.triage_picture())",
            timeout or max(self.timeout, 300))
        text = "\n".join(lines)
        start = text.find("{")
        if start < 0:
            raise RuntimeError("The core triage gave no map data: " + text[-500:])
        return json.loads(text[start:text.rfind("}") + 1])

    def shutdown(self):
        try:
            if self.process.poll() is None:
                assert self.process.stdin is not None
                self.process.stdin.write("-gdb-exit\n")
                self.process.stdin.flush()
                self.process.wait(timeout=5)
        except Exception:
            pass
        if self.process.poll() is None:
            self.process.kill()
