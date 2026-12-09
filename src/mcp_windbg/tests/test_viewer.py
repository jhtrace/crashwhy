"""The dump viewer's server, with a fake debugger behind it."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from mcp_windbg import crash_map, viewer

PICTURES = Path(__file__).parent / "crash_map"


class FakeBackend(viewer.Backend):
    kind = "gdb"
    platform = "linux-core"

    def __init__(self, source_dirs=()):
        super().__init__("/tmp/core", source_dirs)
        self.picture = json.loads((PICTURES / "linux-core-heap-overrun.json").read_text(encoding="utf-8"))
        self.commands = []
        self.closed = False

    def crash_map(self):
        return crash_map.build_picture_model(self.picture)

    def threads(self):
        return [{"id": "1", "title": "thread 1", "label": "got SIGABRT", "event": True}]

    def stack(self, thread):
        return [{"n": 0, "name": "TrimCache", "function": "TrimCache", "source": "app.cpp:120", "user": True}]

    def variables(self, thread, frame):
        return [f"i = {thread}/{frame}"]

    def memory(self, address, length):
        return viewer._rows(bytes(range(min(length, 64))), address)

    def describe(self, address):
        return [f"about 0x{address:x}"]

    def modules(self):
        return [{"name": "fabd", "kind": "yours", "start": "", "end": "", "symbols": ""}]

    def command(self, text):
        self.commands.append(text)
        return "ran " + text

    def close(self):
        self.closed = True


@pytest.fixture
def running(tmp_path):
    (tmp_path / "app.cpp").write_text("\n".join(f"line {n}" for n in range(1, 200)), encoding="utf-8")
    (tmp_path / "secret.txt").write_text("no", encoding="utf-8")
    backend = FakeBackend([str(tmp_path)])
    server, url = viewer.start(backend)
    base, token = url.split("/?t=")
    yield backend, base, token, tmp_path
    server.shutdown()
    server.server_close()


def _get(base, path, token=None, data=None, host=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Token"] = token
    if host:
        headers["Host"] = host
    req = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None,
                                 headers=headers)
    with urllib.request.urlopen(req, timeout=10) as r:
        body = r.read()
        return json.loads(body) if r.headers.get("Content-Type", "").startswith("application/json") else body.decode()


def test_every_request_needs_the_token_and_this_machine(running):
    backend, base, token, _ = running
    for path in ("/", "/map", "/api/threads"):
        with pytest.raises(urllib.error.HTTPError) as e:
            _get(base, path)
        assert e.value.code == 403
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(base, "/api/threads", token, host="evil.example:80")
    assert e.value.code == 403
    with pytest.raises(urllib.error.HTTPError):
        _get(base, "/api/command", "wrong" + token[5:], data={"command": "shell rm -rf /"})
    assert backend.commands == []


def test_page_map_and_api(running):
    backend, base, token, _ = running
    page = _get(base, f"/?t={token}")
    assert token in page and "__TOKEN__" not in page
    assert "Content-Security-Policy" in _get(base, "/map", token)
    assert _get(base, "/api/threads", token)[0]["event"]
    assert _get(base, "/api/stack?thread=1", token)[0]["user"]
    assert _get(base, "/api/vars?thread=7&frame=3", token) == ["i = 7/3"]
    assert _get(base, "/api/command", token, data={"command": "bt"}) == {"output": "ran bt"}
    assert _get(base, "/api/modules", token)[0]["name"] == "fabd"


def test_memory_marks_the_overrun_the_triage_found(running):
    backend, base, token, _ = running
    memory = backend.crash_map()["memory"]
    start = int(memory["base"], 16) - 16
    got = _get(base, f"/api/memory?address=0x{start:x}&length=128", token)
    assert got["address"] == f"0x{start:x}" and got["about"] == [f"about 0x{start:x}"]
    roles = {m["role"]: m for m in got["marks"]}
    assert set(roles) == {"block", "header", "next", "write"}
    assert roles["block"]["start"] == 16
    assert roles["header"]["start"] == 16 + memory["header"]["offset"] and "damaged" in roles["header"]["label"]
    # Far away from it: no marks.
    assert _get(base, "/api/memory?address=0x1000&length=64", token)["marks"] == []


def test_bad_input_is_an_error_not_a_crash(running):
    _, base, token, _ = running
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(base, "/api/memory?address=not-hex", token)
    assert e.value.code == 500
    assert _get(base, "/api/threads", token)  # still serving


def test_source_shows_source_files_only(running):
    _, base, token, folder = running
    got = _get(base, "/api/source?path=D:/build/app.cpp&line=50", token)
    assert got["found"] and got["lines"]["50"] == "line 50" and "80" not in got["lines"]
    assert not _get(base, f"/api/source?path={folder / 'secret.txt'}&line=1", token)["found"]
    assert not _get(base, "/api/source?path=/etc/passwd&line=1", token)["found"]


def test_marks_only_for_an_overrun():
    assert viewer.marks(None, 0, 10) == []
    assert viewer.marks({"kind": "null", "address": "0x4"}, 0, 10) == []


def test_detect_reads_the_first_bytes(tmp_path):
    cases = {"a.dmp": b"MDMP....", "k.dmp": b"PAGEDU64", "core": b"\x7fELF\x02\x01", "vmcore": b"\x7fELF\x02\x01",
             "dump.kdump": b"KDUMP   x"}
    want = {"a.dmp": "cdb", "k.dmp": "kd", "core": "gdb", "vmcore": "drgn", "dump.kdump": "drgn"}
    for name, head in cases.items():
        (tmp_path / name).write_bytes(head + b"\0" * 64)
        assert viewer.detect(str(tmp_path / name)) == want[name], name
    (tmp_path / "x.txt").write_bytes(b"hello")
    with pytest.raises(ValueError):
        viewer.detect(str(tmp_path / "x.txt"))


def test_windows_output_loses_prompt_and_link_text():
    from mcp_windbg.code_refs import _db_bytes
    from mcp_windbg.viewer import _clean_windows

    db = ["0:000> 00007ff7`87960000  4d 5a 90 00 03 00 00 00-04 00 00 00 ff ff 00 00  MZ..............",
          "00007ff7`87960010  b8 00 00 00 00 00 00 00-40 00 00 00 00 00 00 00  ........@......."]
    # The first row carries the prompt; dropping it would shift every byte by 16.
    assert _db_bytes(_clean_windows(db))[:2] == b"MZ"
    lines = _clean_windows(["3: kd> Browse module", "Set bu breakpoint", "3: kd> (fffff800`10a01000)   nt!foo",
                            "Mapping PEB regions...", "Unable to get a", "Unable to get b", "Unable to get c",
                            "1: kd> done"])
    assert lines == ["(fffff800`10a01000)   nt!foo", "Unable to get a", "  (and 2 more like it)", "done"]


@pytest.mark.parametrize("typed, gdb", [
    ("k", ["bt"]),
    ("kn 20", ["bt 32"]),  # WinDbg counts are hex
    ("~*k", ["thread apply all bt"]),
    ("~2kn", ["thread apply 2 bt"]),
    ("~3s", ["thread 3"]),
    ("r rax,rbx", ["p/x $rax", "p/x $rbx"]),
    ("u rip", ["x/10i $rip"]),
    ("db 7f00`12345678 L20", ["x/32xb 0x7f0012345678"]),
    ("dps @rsp L4", ["x/4a $rsp"]),
    ("dt mymod!Foo 1234abcd", ["p *(Foo *)0x1234abcd"]),
    ("dv /t", ["info args", "info locals"]),
    ("ln 401000", ["info symbol 0x401000", "info line *0x401000"]),
    ("x fabd!Send*", ["info functions ^Send.*$", "info variables ^Send.*$"]),
])
def test_windbg_commands_read_as_gdb(typed, gdb):
    from mcp_windbg import viewer_commands as vc
    assert vc.to_gdb(vc.parse(typed)) == gdb


@pytest.mark.parametrize("typed", ["bt", "p x", "print g_banner", "x/4x $sp", "info threads", "ptype struct s"])
def test_gdb_commands_pass_through(typed):
    from mcp_windbg import viewer_commands as vc
    assert vc.parse(typed) is None


def test_reports_and_live_only_requests():
    from mcp_windbg import viewer_commands as vc
    assert vc.parse("!analyze -v").verb == "report"
    assert vc.parse("!address 7fff0000").verb == "address"
    for typed in ("g", "p", "bp main", "q"):
        assert vc.parse(typed).verb == "live_only"


def test_frame_disassembly_registers_and_reports(running):
    backend, base, token, _ = running
    backend.registers = lambda thread, frame: [f"rip=0000000000401000 ({thread}/{frame})"]
    backend.disassembly = lambda thread, frame: {"lines": ["a", "b"], "current": 1, "note": ""}
    backend.REPORTS = [{"id": "analyze", "title": "Automatic analysis", "about": "x", "run": ["info program"]}]
    assert _get(base, "/api/registers?thread=1&frame=2", token) == ["rip=0000000000401000 (1/2)"]
    assert _get(base, "/api/disassembly?thread=1&frame=0", token)["current"] == 1
    assert _get(base, "/api/reports", token) == [{"id": "analyze", "title": "Automatic analysis", "about": "x"}]
    out = _get(base, "/api/report?id=analyze", token)["output"]
    assert out.startswith("Triage: ") and "> info program\nran info program" in out


def test_windows_backend_reopens_a_debugger_that_exited(monkeypatch):
    from mcp_windbg.debug_session import DebuggerExitedError

    opened = []

    class Session:
        def __init__(self):
            opened.append(self)

        def send_command(self, command, timeout=None):
            if command == "!crash" or (command == "!flaky" and len(opened) == 1):
                raise DebuggerExitedError("gone")
            return [f"0: kd> ran {command}"]

        def shutdown(self):
            pass

    monkeypatch.setattr(viewer.WindowsBackend, "_open", lambda self: Session())
    b = viewer.WindowsBackend("x.dmp", kernel=True)
    assert b.run("!flaky") == ["ran !flaky"]  # reopened once, then it worked
    assert "twice" in b.run("!crash")[0]
    assert b.run("k") == ["ran k"]


def test_windows_symbols_add_microsoft_server(monkeypatch):
    monkeypatch.delenv("_NT_SYMBOL_PATH", raising=False)
    path = viewer.windows_symbols(r"C:\build\pdb")
    assert path.startswith("C:\\build\\pdb;srv*") and path.endswith(viewer.MS_SYMBOLS)
    assert viewer.windows_symbols("srv*C:\\s*https://example") == "srv*C:\\s*https://example"


def test_hub_events_notes_and_state(running):
    backend, base, token, _ = running
    first = _get(base, "/api/events?since=0", token)["seq"]
    backend.hub.post("command", command="k", output="#0 main")
    note = backend.hub.note(title="the block is too small", evidence="dump", thread="1", frame=2)
    got = _get(base, f"/api/events?since={first}", token)
    assert [e["type"] for e in got["events"]] == ["command", "note"]
    assert got["events"][1]["note"]["id"] == note["id"] == 1
    assert _get(base, "/api/notes", token)[0]["title"] == "the block is too small"
    _get(base, "/api/state", token, data={"view": "threads", "thread": "1", "frame": 2, "secret": "x"})
    assert backend.hub.state["frame"] == 2 and "secret" not in backend.hub.state
    # A long poll returns as soon as something arrives.
    import threading
    threading.Timer(0.3, lambda: backend.hub.post("show", view="overview")).start()
    later = _get(base, f"/api/events?since={got['seq']}&wait=10", token)
    assert later["events"][0]["view"] == "overview"


def test_shared_session_is_not_closed_by_the_viewer():
    class Session:
        closed = False

        def shutdown(self):
            Session.closed = True

        def send_command(self, command, timeout=None):
            return []

    b = viewer.WindowsBackend("x.dmp", session=Session())
    b.close()
    assert not Session.closed


def test_view_command_opens_and_serves(monkeypatch, capsys):
    backend = FakeBackend()
    served = {}
    monkeypatch.setattr(viewer, "open_backend", lambda *a: backend)
    monkeypatch.setattr(viewer, "serve", lambda b, port, browser: served.update(b=b, port=port, browser=browser))
    viewer.main(["/tmp/core", "--kind", "gdb", "--port", "0", "--no-browser"])
    assert served == {"b": backend, "port": 0, "browser": False}
    assert "Opening /tmp/core" in capsys.readouterr().out


def test_view_command_says_why_a_dump_did_not_open(monkeypatch, capsys):
    def fail(*a):
        raise RuntimeError("Could not find cdb.exe")
    monkeypatch.setattr(viewer, "open_backend", fail)
    with pytest.raises(SystemExit) as e:
        viewer.main(["missing.dmp", "--kind", "cdb"])
    assert e.value.code == 1
    out = capsys.readouterr().out
    assert "Could not open the dump: Could not find cdb.exe" in out and "winget" in out


def test_serve_prints_the_address_and_closes_on_ctrl_c(monkeypatch, capsys):
    class Interrupted:
        def wait(self):
            raise KeyboardInterrupt
    backend = FakeBackend()
    import threading
    from types import SimpleNamespace
    # Only the viewer's own wait is interrupted; the HTTP server keeps real threading.
    monkeypatch.setattr(viewer, "threading", SimpleNamespace(Thread=threading.Thread, Event=Interrupted))
    viewer.serve(backend, 0, open_browser=False)
    assert "/?t=" in capsys.readouterr().out and backend.closed


def test_pick_dump_asks_when_there_is_no_dialog(monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setattr("builtins.input", lambda prompt: ' "C:\\dumps\\app.dmp" ')
    assert viewer.pick_dump() == "C:\\dumps\\app.dmp"

    def eof(prompt):
        raise EOFError
    monkeypatch.setattr("builtins.input", eof)
    assert viewer.pick_dump() is None
