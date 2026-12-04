"""draw_crash_map, built from the recorded triage transcripts.

The page is drawn from the same Triage the text report comes from, so these
tests replay the transcripts in ``thread_triage/`` and check what the page
will show: which threads stand as towers, which objects and lines join them,
and that every story step says where it comes from.
"""

from __future__ import annotations

import json
import re

import pytest
from mcp.types import CallToolRequestParams

from mcp_windbg import crash_map, thread_triage
from mcp_windbg import server as server_module

from pathlib import Path

from mcp_windbg import kernel_triage

TRANSCRIPTS = Path(__file__).parent / "thread_triage"
KERNEL_TRANSCRIPTS = Path(__file__).parent / "kernel_triage"
PICTURES = Path(__file__).parent / "crash_map"


class Replay:
    """A session that answers from a recorded triage transcript, in order."""

    def __init__(self, name: str):
        self.calls = json.loads((TRANSCRIPTS / f"{name}.json").read_text(encoding="utf-8"))
        self.sent = []

    def send_command(self, command, timeout=None):
        call = self.calls.pop(0)
        assert command == call["command"]
        self.sent.append(command)
        return call["output"]


class KernelReplay(Replay):
    def __init__(self, name: str):
        self.calls = json.loads((KERNEL_TRANSCRIPTS / f"{name}.json").read_text(encoding="utf-8"))
        self.sent = []


def _kernel_picture(name):
    return kernel_triage.picture(*kernel_triage.run_kernel_triage(KernelReplay(name), timeout=60))


def _picture(name):
    """A Linux core triage's picture, as gdb_triage.picture made it from a real core of
    examples/linux-scenarios (gdb is not needed to replay it)."""
    return json.loads((PICTURES / f"{name}.json").read_text(encoding="utf-8"))


def _check_model(model):
    frames = {f["id"] for t in model["towers"] for f in t["frames"]}
    objects = {o["id"] for o in model["objects"]}
    links = {lk["id"] for lk in model["links"]}
    towers = {t["id"] for t in model["towers"]}
    assert model["steps"]
    for step in model["steps"]:
        assert step["evidence"] in ("dump", "code", "inferred", "ai")
        assert set(step["frames"]) <= frames, step
        assert set(step["objects"]) <= objects, step
        assert set(step["links"]) <= links, step
        assert set(step["towers"]) <= towers, step
    system = model["system"]
    assert set(system["hot"]["towers"]) <= towers
    assert {t["tower"] for t in system["threads"]} == towers


def _triage(name):
    return thread_triage.run_triage(Replay(name), timeout=60)


def _model(name, **kw):
    return crash_map.build_model(_triage(name), **kw)


def _texts(model, evidence=None):
    return [s["text"] for s in model["steps"] if evidence is None or s["evidence"] == evidence]


def test_every_step_says_where_it_comes_from_and_points_at_real_items():
    for name in ("deadlock", "scenario-x64-race-mini", "scenario-x64-overrun-full",
                 "scenario-x64-chain-400-mini-nopdb", "democrash1", "scenario-x64-cppex-mini"):
        model = _model(name)
        frames = {f["id"] for t in model["towers"] for f in t["frames"]}
        objects = {o["id"] for o in model["objects"]}
        links = {lk["id"] for lk in model["links"]}
        towers = {t["id"] for t in model["towers"]}
        assert model["steps"], name
        for step in model["steps"]:
            assert step["evidence"] in ("dump", "code", "inferred", "ai")
            assert set(step["frames"]) <= frames, (name, step)
            assert set(step["objects"]) <= objects, (name, step)
            assert set(step["links"]) <= links, (name, step)
            assert set(step["towers"]) <= towers, (name, step)
        for link in model["links"]:
            assert link["from"] in frames and link["to"] in objects
            assert link["evidence"] in ("dump", "code")


def test_race_plays_the_null_store_before_the_read_as_inferred():
    model = _model("scenario-x64-race-mini")
    first = model["steps"][0]
    assert first["evidence"] == "dump" and first["text"].startswith("Thread 45: Access violation")
    crash = model["towers"][0]
    assert crash["event"] and crash["threads"] == [45]
    assert crash["crash"] == first["frames"][0]
    beats = [s for s in model["steps"] if (s["title"] or "").startswith("Likely order")]
    assert [s["evidence"] for s in beats] == ["inferred"] * 3
    assert "Thread 44 runs ReloadConfig and stores null to g_config" in beats[0]["text"]
    assert beats[0]["source"].endswith("app.cpp:433")
    assert "thread 45 reads g_config in HandleRequest" in beats[1]["text"]
    # The store is from the code, the thread inside the function from the dump:
    # the line joining them is drawn as code.
    (store,) = [lk for lk in model["links"] if "write 0" in lk["kind"]]
    assert store["evidence"] == "code"
    assert any(o["label"] == "scenarios!g_config" for o in model["objects"])


def test_deadlock_draws_holds_and_waits_and_the_order_they_were_taken_in():
    model = _model("deadlock")
    kinds = {(lk["text"]) for lk in model["links"] if lk["evidence"] == "dump"}
    assert "thread 39 waits for g_ledgerLock" in kinds
    assert "thread 40 holds g_ledgerLock" in kinds
    beats = [s["text"] for s in model["steps"] if (s["title"] or "").startswith("Likely order")]
    assert beats[0].startswith("Thread 39 enters g_accountsLock in TransferFunds")
    assert beats[0].endswith("thread-triage-demo.cpp:97).")
    assert len(beats) == 4
    # The triage's own sentence closes the cycle, once.
    assert sum(t.startswith("A deadlock") for t in _texts(model)) == 1
    assert model["title"] == "Hang (no crash)"


def test_heap_overrun_names_the_copy_and_the_thread_that_called_it():
    model = _model("scenario-x64-overrun-full")
    beats = [s["text"] for s in model["steps"] if (s["title"] or "").startswith("Likely order")]
    assert beats[0].startswith("Thread 44, in PacketWriter, calls BuildPacket, which copies into g_packet "
                               "(a 48-byte block) with strcpy")
    assert any("HELLO-FROM-PACKET-WRITER" in t for t in _texts(model, "dump"))


def test_quiet_threads_go_to_the_back_row():
    model = _model("deadlock")
    rows = {tuple(t["threads"]): t["row"] for t in model["towers"]}
    assert rows[(39,)] == 0 and rows[(40,)] == 0
    assert rows[tuple(range(1, 28))] == 1


def test_long_system_runs_fold_into_one_box():
    model = _model("scenario-x64-race-mini")
    folds = [f for t in model["towers"] for f in t["frames"] if f.get("fold")]
    assert folds and all(len(f["fold"]) >= crash_map.FOLD_RUN - 1 for f in folds)
    for tower in model["towers"]:
        assert len(tower["frames"]) <= crash_map.MAX_TOWER_FRAMES


def test_source_lines_are_embedded_from_source_dirs(tmp_path):
    (tmp_path / "thread-triage-demo.cpp").write_text(
        "\n".join(f"line {n}" for n in range(1, 200)), encoding="utf-8")
    model = _model("deadlock", source_dirs=[str(tmp_path)])
    (path,) = [p for p in model["sources"] if p.endswith("thread-triage-demo.cpp")]
    assert model["sources"][path]["97"] == "line 97"
    assert "300" not in model["sources"][path]
    # Without the folder, file:line stays and no code is shown.
    assert _model("deadlock")["sources"] == {}


def test_ai_story_is_drawn_as_its_own_kind_on_the_named_frames():
    story = [{"text": "ReloadConfig frees the old config while readers may hold it.",
              "threads": [44], "functions": ["ReloadConfig"], "objects": ["g_config"],
              "source": "D:\\a\\mcp-windbg\\mcp-windbg\\build\\app.cpp:439"}]
    model = _model("scenario-x64-race-mini", story=story)
    step = model["steps"][-1]
    assert step["evidence"] == "ai"
    tower = next(t for t in model["towers"] if 44 in t["threads"])
    frame = next(f for f in tower["frames"] if f["short"] == "ReloadConfig")
    assert step["frames"] == [frame["id"]]
    assert step["objects"] and step["links"]


def test_page_carries_the_model_and_cannot_be_closed_by_its_text(tmp_path):
    triage = _triage("deadlock")
    triage.findings.append("a </script><script>alert(1)</script> b")
    path, model = crash_map.write_map(triage, str(tmp_path / "map.html"))
    html = open(path, encoding="utf-8").read()
    assert "__CRASH_MAP_DATA__" not in html
    assert "</script><script>alert" not in html
    data = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S).group(1)
    assert json.loads(data)["title"] == model["title"]
    assert "Content-Security-Policy" in html and "default-src 'none'" in html


# --- the tool --------------------------------------------------------------------------

@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def handler(monkeypatch):
    monkeypatch.setattr(server_module, "_sessions", {})
    captured = {}
    real_server = server_module.Server

    def record_handlers(*args, **kwargs):
        captured.update(kwargs)
        return real_server(*args, **kwargs)

    monkeypatch.setattr(server_module, "Server", record_handlers)
    server_module._create_server()
    return captured["on_call_tool"]


@pytest.mark.anyio
async def test_the_tool_reuses_the_last_triage(handler, tmp_path):
    replay = Replay("deadlock")
    server_module._sessions["cdb-0123abcd"] = {"session": replay, "kind": "cdb", "label": "dump x.dmp"}
    await handler(None, CallToolRequestParams(name="triage_threads", arguments={"session_id": "cdb-0123abcd"}))
    sent = len(replay.sent)
    out = tmp_path / "m.html"
    result = await handler(None, CallToolRequestParams(name="draw_crash_map", arguments={
        "session_id": "cdb-0123abcd", "output_path": str(out)}))
    text = result.content[0].text
    assert f"Crash map written to {out}" in text
    assert "No source file was found" in text
    assert len(replay.sent) == sent, "the map must not run the triage again"
    assert out.is_file()


@pytest.mark.anyio
async def test_the_tool_runs_the_triage_when_none_ran(handler, tmp_path):
    server_module._sessions["cdb-0123abcd"] = {"session": Replay("scenario-x64-race-mini"), "kind": "cdb",
                                               "label": "dump x.dmp"}
    result = await handler(None, CallToolRequestParams(name="draw_crash_map", arguments={
        "session_id": "cdb-0123abcd", "output_path": str(tmp_path / "m.html"),
        "story": [{"text": "My own step.", "threads": [44]}]}))
    assert "1 yours" in result.content[0].text


# --- the whole-system strip and the memory picture ---------------------------------------

def test_overview_puts_the_problem_in_your_module_and_the_crashed_thread():
    model = _model("scenario-x64-race-mini")
    system = model["system"]
    assert system["platform"] == "windows-user" and system["user_in_dump"] and not system["kernel_in_dump"]
    assert system["process"]["name"] == "scenarios.exe"
    hot = [m["name"] for m in system["modules"] if m["hot"]]
    assert hot == ["scenarios"]
    assert system["modules"][0]["kind"] == "yours"
    crashed = next(t for t in model["towers"] if t["event"])
    assert system["hot"]["tower"] == crashed["id"]
    # The thread that stores the null is in the cause too.
    nuller = next(t for t in model["towers"] if 44 in t["threads"])
    assert nuller["id"] in system["hot"]["towers"]
    assert system["verdict"].startswith("A race on")


def test_a_hang_has_no_crashed_thread_but_the_cycle_is_hot():
    model = _model("deadlock")
    system = model["system"]
    assert system["hot"]["tower"] is None
    cycle = {t["id"] for t in model["towers"] if t["threads"] in ([39], [40])}
    assert cycle <= set(system["hot"]["towers"])
    assert system["hot"]["module"] == "thread_triage_demo"


def test_heap_overrun_is_drawn_as_the_block_the_header_and_the_write():
    memory = _model("scenario-x64-overrun-full")["memory"]
    assert memory["kind"] == "overrun"
    assert memory["base"] == "0x2e4a0020860"            # the data after the 16-byte entry header
    assert memory["block"]["size"] == 48 and "g_packet" in memory["block"]["label"]
    assert memory["header"] == {"offset": 48, "size": 16, "address": "0x2e4a0020890",
                                "label": "next block's header", "damaged": True}
    write = memory["write"]
    assert write["evidence"] == "inferred" and write["at_least"]
    assert write["size"] > memory["block"]["size"]
    assert "strcpy" in write["label"] and write["text"].startswith("HELLO-FROM-PACKET-WRITER")


def test_null_read_is_drawn_against_page_zero():
    memory = _model("scenario-x64-race-mini")["memory"]
    assert memory == {"kind": "null", "base": "0x0", "address": "0x24", "pointer": "g_config",
                      "function": "HandleRequest", "access": "read"}
    assert _model("deadlock")["memory"] is None


# --- other dump kinds: Windows kernel, Linux core ---------------------------------------

def test_kernel_deadlock_draws_the_cycle_and_not_the_bug_check_as_the_crash():
    picture = _kernel_picture("deadlock-kernel")
    model = crash_map.build_picture_model(picture)
    _check_model(model)
    beats = [s["text"] for s in model["steps"] if (s["title"] or "").startswith("Likely order")]
    assert len(beats) == 4
    assert re.match(r"Thread \w+ takes fabnet!g_statsLock in fabnet!StatsWorker\.", beats[0])
    assert "so it waits" in beats[-1]
    assert not any(t["event"] for t in model["towers"])
    system = model["system"]
    assert system["kernel_in_dump"] and not system["user_in_dump"]
    assert system["hot"]["module"] == "fabnet"
    assert [lk["kind"] for lk in model["links"]].count("waits for") == 2


def test_kernel_pool_overrun_draws_the_block_in_front_and_its_text():
    model = crash_map.build_picture_model(_kernel_picture("poolover-kernel"))
    _check_model(model)
    memory = model["memory"]
    assert memory["kind"] == "overrun" and memory["block"]["size"] == 0x40
    assert memory["header"]["damaged"] and memory["header"]["size"] == 0x10
    assert memory["write"]["evidence"] == "dump"
    assert memory["write"]["size"] > memory["block"]["size"]
    assert memory["write"]["text"].startswith("FABNET-RX-FRAME")
    assert [m["name"] for m in model["system"]["modules"] if m["hot"]] == ["fabnet"]
    assert "Wdf01000" not in [m["name"] for m in model["system"]["modules"] if m["kind"] == "yours"]


def test_kernel_stale_pointer_names_the_vendor_and_strips_windbg_address_ticks():
    model = crash_map.build_picture_model(_kernel_picture("stale-kernel"))
    _check_model(model)
    kinds = {m["name"]: m["kind"] for m in model["system"]["modules"]}
    assert kinds["fabnet"] == "yours" and kinds["contosoflt"] == "vendor"
    assert not any(re.search(r"[0-9a-f]{8}`[0-9a-f]{8}", s["text"]) for s in model["steps"])
    assert {o["kind"] for o in model["objects"] if "+0x" in o["label"]} <= {"function"}


def test_linux_core_deadlock_plays_the_lock_order_at_the_lines_that_name_the_locks():
    model = crash_map.build_picture_model(_picture("linux-core-deadlock"))
    _check_model(model)
    assert model["title"] == "fabd, hang (stopped on purpose with SIGABRT)"
    beats = [s for s in model["steps"] if (s["title"] or "").startswith("Likely order")]
    assert [b["text"] for b in beats] == [
        "Thread 5 takes g_statsLock in PublishStats.",
        "Thread 16 takes g_routeLock in UpdateRoutes.",
        "Thread 5 then asks for g_routeLock in PublishStats, but thread 16 holds it, so it waits.",
        "Thread 16 then asks for g_statsLock in UpdateRoutes, but thread 5 holds it, so it waits.",
    ]
    assert [b["source"].rsplit("/", 1)[-1] for b in beats] == ["app.cpp:199", "app.cpp:187", "app.cpp:201", "app.cpp:191"]
    assert all(b["links"] for b in beats)
    # The watchdog stopped the process: no thread is drawn as the crash.
    assert not any(t["event"] for t in model["towers"])
    assert model["system"]["process"]["name"] == "fabd"


def test_linux_core_heap_overrun_memory_matches_the_free_that_failed():
    picture = _picture("linux-core-heap-overrun")
    memory = picture["memory"]
    base = int(memory["base"], 16)
    # The freed block glibc rejected is the next block: its size word is the one the text covers.
    assert "0x%x" % (base + memory["next"]["offset"]) in " ".join(picture["findings"])
    assert memory["header"]["offset"] < memory["write"]["size"] <= memory["next"]["offset"]
    assert memory["write"]["label"] == "the text of `g_banner`"
    model = crash_map.build_picture_model(picture)
    _check_model(model)
    assert model["memory"] == memory


def test_linux_core_null_pointer_names_the_global():
    model = crash_map.build_picture_model(_picture("linux-core-nulled-session"))
    _check_model(model)
    assert model["memory"]["pointer"] == "g_session" and model["memory"]["address"] == "0x4"
    assert model["system"]["hot"]["module"] == "fabd"
    assert any(o["label"] == "g_session" for o in model["objects"])


@pytest.mark.anyio
async def test_the_tool_draws_kernel_sessions(handler, tmp_path):
    server_module._sessions["kd-0123abcd"] = {"session": KernelReplay("deadlock-kernel"), "kind": "kd",
                                              "label": "kernel dump x"}
    out = tmp_path / "k.html"
    result = await handler(None, CallToolRequestParams(name="draw_crash_map", arguments={
        "session_id": "kd-0123abcd", "output_path": str(out)}))
    assert f"Crash map written to {out}" in result.content[0].text
    data = re.search(r'id="data">(.*?)</script>', out.read_text(encoding="utf-8"), re.S).group(1)
    assert json.loads(data.replace("<\\/", "</"))["system"]["platform"] == "windows-kernel"


class _PictureSession:
    def __init__(self, picture):
        self._picture = picture

    def triage_picture(self, timeout=None):
        return self._picture

    def picture(self):
        return self._picture


@pytest.mark.anyio
@pytest.mark.parametrize("kind", ["gdb", "drgn"])
async def test_the_tool_draws_linux_sessions(handler, tmp_path, kind):
    server_module._sessions[f"{kind}-0123abcd"] = {
        "session": _PictureSession(_picture("linux-core-nulled-session")), "kind": kind,
        "label": f"core {tmp_path / 'core'}"}
    result = await handler(None, CallToolRequestParams(name="draw_crash_map", arguments={
        "session_id": f"{kind}-0123abcd"}))
    text = result.content[0].text
    assert f"crash-map-{kind}-0123abcd.html" in text
    assert (tmp_path / f"crash-map-{kind}-0123abcd.html").is_file()
