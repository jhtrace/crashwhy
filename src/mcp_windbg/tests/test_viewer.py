"""The dump viewer's server, with a fake debugger behind it."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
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

    def describe(self, address, deep=False):
        return [f"about 0x{address:x}"] + (["region: heap"] if deep else [])

    def modules(self):
        return [{"name": "fabd", "kind": "yours", "start": "", "end": "", "symbols": ""}]

    def command(self, text):
        self.commands.append(text)
        return "ran " + text

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def _own_state(tmp_path, monkeypatch):
    # The recent list, notes and layout go to the person's profile; keep tests out of it.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "state"))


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
    viewer.main(["/tmp/core", "--kind", "gdb", "--source-dir", "/src", "--port", "0", "--no-browser"])
    ws = served.pop("b")
    assert ws.backend is backend and served == {"port": 0, "browser": False}
    # Recent reopens it with what the command line gave.
    assert ws.recent()[0]["kind"] == "gdb" and ws.recent()[0]["source_dirs"] == ["/src"]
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
    monkeypatch.setattr(viewer, "threading", SimpleNamespace(Thread=threading.Thread, Event=Interrupted, Lock=threading.Lock))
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


# --- the workspace: start empty, File > Open, swap, close -------------------------------

@pytest.fixture
def empty(tmp_path):
    opened = []

    def opener(path, kind, source_dirs, symbols, executable, vmlinux):
        b = FakeBackend(source_dirs)
        b.dump = path
        opened.append((b, kind, source_dirs, symbols))
        return b
    ws = viewer.Workspace(opener=opener, recent_file=tmp_path / "state" / "recent.json")
    server, url = viewer.start(ws)
    base, token = url.split("/?t=")
    yield ws, opened, base, token, tmp_path
    server.shutdown()
    server.server_close()


def _err(base, path, token, data=None):
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(base, path, token, data)
    return e.value.code, json.loads(e.value.read())


def test_workspace_starts_with_no_dump(empty):
    ws, opened, base, token, tmp = empty
    info = _get(base, "/api/info", token)
    assert info["open"] is False and info["can_open"] is True and info["recent"] == []
    assert "crashwhy" in _get(base, "/", token)
    code, body = _err(base, "/api/threads", token)
    assert code == 409 and body["no_dump"] and "File > Open" in body["error"]
    assert _get(base, "/api/events?since=0", token)["events"] == []
    assert _get(base, "/api/notes", token) == []


def test_open_swap_and_close_a_dump(empty):
    ws, opened, base, token, tmp = empty
    a, b = tmp / "a.dmp", tmp / "b.dmp"
    a.write_bytes(b"MDMP")
    b.write_bytes(b"MDMP")
    info = _get(base, "/api/open", token, {"path": str(a), "kind": "gdb", "source_dirs": "C:/src; D:/lib"})
    assert info["open"] and info["dump"] == str(a) and info["generation"] == 1
    assert opened[0][1:] == ("gdb", ["C:/src", "D:/lib"], None)
    assert _get(base, "/api/threads", token)[0]["id"] == "1"
    _get(base, "/api/open", token, {"path": str(b)})
    assert opened[0][0].closed and not opened[1][0].closed
    recent = _get(base, "/api/recent", token)
    assert [r["path"] for r in recent] == [str(b.resolve()), str(a.resolve())]
    assert recent[1]["kind"] == "gdb" and recent[1]["source_dirs"] == ["C:/src", "D:/lib"] and recent[1]["exists"]
    info = _get(base, "/api/close", token, {})
    assert info["open"] is False and opened[1][0].closed and info["generation"] == 3


def test_open_reports_what_went_wrong(empty):
    ws, opened, base, token, tmp = empty
    code, body = _err(base, "/api/open", token, {"path": str(tmp / "missing.dmp")})
    assert code == 500 and "No such file" in body["error"]
    bad = tmp / "bad.dmp"
    bad.write_bytes(b"MDMP")

    def fails(*a):
        raise RuntimeError("Could not find cdb.exe")
    ws.opener = fails
    code, body = _err(base, "/api/open", token, {"path": str(bad)})
    assert "Could not find cdb.exe" in body["error"] and "winget" in body["error"]
    assert _get(base, "/api/info", token)["open"] is False


def test_a_failed_first_read_closes_the_debugger(empty, tmp_path):
    ws, opened, base, token, tmp = empty
    dump = tmp / "c.dmp"
    dump.write_bytes(b"MDMP")

    class Broken(FakeBackend):
        def crash_map(self):
            raise RuntimeError("triage failed")
    made = []
    ws.opener = lambda *a: made.append(Broken()) or made[-1]
    _err(base, "/api/open", token, {"path": str(dump)})
    assert made[0].closed and ws.backend is None


def test_browse_lists_folders_and_dumps_first(empty):
    ws, opened, base, token, tmp = empty
    (tmp / "sub").mkdir()
    (tmp / "zz.dmp").write_bytes(b"x" * 10)
    (tmp / "notes.txt").write_text("hi")
    (tmp / ".hidden").write_text("no")
    listing = _get(base, f"/api/browse?dir={urllib.parse.quote(str(tmp))}", token)
    names = [e["name"] for e in listing["entries"]]
    assert names.index("sub") < names.index("zz.dmp") < names.index("notes.txt")
    assert ".hidden" not in names
    assert next(e for e in listing["entries"] if e["name"] == "zz.dmp") == {"name": "zz.dmp", "dir": False, "size": 10, "dump": True}
    assert listing["parent"] == str(tmp.resolve().parent)
    code, body = _err(base, "/api/browse?dir=" + urllib.parse.quote(str(tmp / "nope")), token)
    assert "No such folder" in body["error"]


def test_prefs_and_user_notes_are_kept(empty):
    ws, opened, base, token, tmp = empty
    _get(base, "/api/prefs", token, {"theme": "dark", "layout": {"t": "g", "tabs": ["command"]}})
    assert _get(base, "/api/prefs", token)["theme"] == "dark"
    code, _ = _err(base, "/api/usernotes", token)
    assert code == 409
    dump = tmp / "n.dmp"
    dump.write_bytes(b"MDMP")
    _get(base, "/api/open", token, {"path": str(dump)})
    _get(base, "/api/usernotes", token, {"text": "freed twice?"})
    assert _get(base, "/api/usernotes", token)["text"] == "freed twice?"
    again = viewer.Workspace(FakeBackend(), recent_file=ws.recent_file)
    again.backend.dump = str(dump)
    assert again.user_notes() == "freed twice?"


def test_a_shared_session_cannot_be_swapped(running):
    backend, base, token, _ = running
    info = _get(base, "/api/info", token)
    assert info["open"] and info["can_open"] is False
    code, body = _err(base, "/api/close", token, {})
    assert "assistant opened" in body["error"] and not backend.closed


def test_view_with_no_dump_serves_an_empty_workspace(monkeypatch):
    served = {}
    monkeypatch.setattr(viewer, "serve", lambda ws, port, browser: served.update(ws=ws, browser=browser))
    viewer.main(["--no-browser"])
    assert isinstance(served["ws"], viewer.Workspace) and served["ws"].backend is None and not served["browser"]


def test_windows_stack_comes_from_the_triage_at_once():
    from mcp_windbg import thread_triage as tt

    class Session:
        def __init__(self):
            self.sent = []

        def send_command(self, command, timeout=None):
            self.sent.append(command)
            return ["00 0000002a`1bcff6e8 00007ffa`11111111 app!Crash+0x10 [C:\\src\\app.cpp @ 12]"]

    frame = tt.Frame(number=0, name="app!Crash", site="app!Crash+0x10", source="C:\\src\\app.cpp:12")
    thread = tt.ThreadInfo(index=3, pid="10", tid="1a2b", detail=[frame])
    triage = tt.Triage.__new__(tt.Triage)
    triage.groups = [tt.Group(state="running", label="crashed", score=1, threads=[thread], frames=["app!Crash"], detail=[frame])]
    session = Session()
    b = viewer.WindowsBackend("x.dmp", session=session, triage=triage)
    b._map = {"system": {"modules": [{"name": "app", "kind": "yours"}]}}
    stack = b.stack("3")
    assert stack[0]["function"] == "app!Crash" and stack[0]["user"] and session.sent == []
    b.stack("3", full=True)
    assert any("~3kn" in c for c in session.sent)


# --- the analysis windows: address boxes, Watch, code and pointers at an address ----------

def test_address_boxes_take_hex_and_reject_the_rest_by_default(running):
    backend, base, token, _ = running
    assert _get(base, "/api/address?expr=7fb7`84000bc0", token) == {"address": "0x7fb784000bc0"}
    code, body = _err(base, "/api/address?expr=@rsp", token)
    assert code == 500 and "not an address" in body["error"]
    assert _get(base, "/api/memory?address=0x1000&length=16", token)["address"] == "0x1000"


def test_watch_code_and_pointers_endpoints(running):
    backend, base, token, _ = running
    rows = _get(base, "/api/watch", token, {"thread": "1", "frame": 0, "exprs": ["i", "this->n"]})
    assert [r["expr"] for r in rows] == ["i", "this->n"] and all("error" in r for r in rows)
    code = _get(base, "/api/code?address=0x401000&count=8", token)
    assert code["address"] == "0x401000" and backend.commands[-1] == "u 401000 L8"
    ptrs = _get(base, "/api/pointers?address=0x2000&count=4", token)
    assert ptrs["address"] == "0x2000" and backend.commands[-1] == "dps 2000 L4"


class _CdbSession:
    """Answers the commands the Windows backend sends, by prefix."""

    def __init__(self, answers):
        self.answers, self.sent = answers, []

    def send_command(self, command, timeout=None):
        self.sent.append(command)
        for prefix, lines in self.answers.items():
            if command.startswith(prefix):
                return list(lines)
        return []


def test_windows_watch_and_expressions_run_in_the_selected_frame():
    session = _CdbSession({
        "dx -r1 count": ["count            : 3 [Type: int]"],
        "dx -r1 nope": ["Error: Unable to bind name 'nope'"],
        "? @rsp": ["Evaluate expression: 181193934568 = 0000002a`1bcff6e8"],
        "? junk": ["Couldn't resolve error at 'junk'"],
    })
    b = viewer.WindowsBackend("x.dmp", session=session)
    rows = b.watch("2", 1, ["count", "nope", "a; .shell"])
    assert rows[0] == {"expr": "count", "value": "count            : 3 [Type: int]"}
    assert rows[1] == {"expr": "nope", "error": "Unable to bind name 'nope'"}
    assert "without ;" in rows[2]["error"]
    assert "~2s; .frame 0n1" in session.sent and not any(".shell" in c for c in session.sent)
    assert b.address_of("@rsp", "2", 1) == 0x2a1bcff6e8
    assert b.address_of("0x10") == 0x10
    with pytest.raises(ValueError, match="junk"):
        b.address_of("junk", "2", 1)
    with pytest.raises(ValueError):
        b.address_of("1; .shell calc")


def test_gdb_watch_reads_and_never_assigns():
    b = viewer.GdbBackend.__new__(viewer.GdbBackend)
    viewer.Backend.__init__(b, "/tmp/core")
    sent = []

    def run(command, timeout=600):
        sent.append(command)
        if command == "print count":
            return ["$1 = 3"]
        if command == "print $rsp":
            return ["$2 = (void *) 0x7ffd1000"]
        if command.startswith("p/x"):
            return ["$3 = 0x7ffd1000"]
        return ["No symbol \"nope\" in current context."]
    b.run = run
    rows = b.watch("1", 0, ["count", "@rsp", "nope", "x = 1", "a == b"])
    assert rows[0]["value"] == "3" and rows[1]["value"] == "(void *) 0x7ffd1000"
    assert rows[2]["error"].startswith("No symbol") and "assignments" in rows[3]["error"]
    assert "print a == b" in sent and not any("x = 1" in c for c in sent)
    assert b.address_of("@rsp", "1", 0) == 0x7ffd1000
    with pytest.raises(ValueError):
        b.address_of("$rsp = 0")


def test_the_page_is_built_from_every_ui_file():
    names = {p.stem for p in (viewer.UI / "js").glob("*.js")}
    assert names == set(viewer.UI_SCRIPTS), "a script in viewer_ui/js is missing from UI_SCRIPTS, or the reverse"
    html = viewer.page_html()
    assert "/*@css*/" not in html and "/*@js*/" not in html and html.count("<script>") == 1


def test_opening_without_the_triage_returns_at_once(tmp_path):
    dump = tmp_path / "core"
    dump.write_bytes(b"x")
    backend = FakeBackend()
    asked = []
    backend.crash_map = lambda: asked.append(1)
    ws = viewer.Workspace(opener=lambda *a: backend, recent_file=tmp_path / "recent.json")
    assert ws.open(str(dump), triage=False) is backend and not asked
    assert ws.recent()[0]["path"] == str(dump)


def test_windows_triage_aside_runs_on_a_debugger_of_its_own(monkeypatch):
    from mcp_windbg import thread_triage as tt
    main = _CdbSession({"~": ["#  0  Id: 10.1a2b Suspend: 0 Teb: 00000000`00000000 Unfrozen",
                              ".  1  Id: 10.1a2c Suspend: 0 Teb: 00000000`00000000 Unfrozen"]})
    aside = _CdbSession({})
    aside.closed = False
    aside.shutdown = lambda: setattr(aside, "closed", True)
    b = viewer.WindowsBackend("x.dmp", session=main)
    b.shared = False
    # Before the triage: the plain thread list, the debugger's current thread as the event.
    threads = b.threads()
    assert [t["id"] for t in threads] == ["0", "1"] and [t["event"] for t in threads] == [False, True]
    assert b.known_map()["towers"] == []
    seen = []
    monkeypatch.setattr(viewer.WindowsBackend, "_open", lambda self: aside)
    monkeypatch.setattr(tt, "run_triage", lambda session, timeout: seen.append(session) or "TRIAGE")
    monkeypatch.setattr(viewer.crash_map, "build_model", lambda triage, source_dirs: {"title": triage, "towers": []})
    assert b.crash_map_aside()["title"] == "TRIAGE"
    assert seen == [aside] and aside.closed and b.crash_map()["title"] == "TRIAGE"
    assert not any("kn" in c for c in main.sent)   # the main debugger was never asked


def test_windows_describe_leaves_the_address_space_walk_until_asked():
    session = _CdbSession({
        "ln ": ["(00007ff6`a1b21a00)   app!TrimCache+0x4c"],
        "lm a ": ["start             end                 module name",
                  "00007ff6`a1b20000 00007ff6`a1b40000   app        (private pdb symbols)"],
        "!address": ["Usage: Stack"],
    })
    b = viewer.WindowsBackend("x.dmp", session=session)
    quick = b.describe(0x7ff6a1b21a4c)
    assert "in module app" in quick and not any(c.startswith("!address") for c in session.sent)
    assert "Usage: Stack" in b.describe(0x7ff6a1b21a4c, deep=True)
