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

TRANSCRIPTS = Path(__file__).parent / "thread_triage"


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


@pytest.mark.anyio
async def test_the_tool_refuses_kernel_sessions(handler):
    server_module._sessions["kd-0123abcd"] = {"session": object(), "kind": "kd", "label": "kernel dump x"}
    with pytest.raises(server_module.MCPError, match="user-mode sessions"):
        await handler(None, CallToolRequestParams(name="draw_crash_map", arguments={"session_id": "kd-0123abcd"}))
