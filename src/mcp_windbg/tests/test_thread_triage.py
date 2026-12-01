"""triage_threads, replayed against recorded cdb sessions.

Each ``thread_triage/*.json`` file is a real transcript: every command
``thread_triage.collect`` sent to cdb.exe, with the output cdb returned. They
were recorded from dumps that ``examples/thread-triage-demo.cpp`` wrote (40
threads: 27 idle pool workers, 6 SRW lock waiters and their holder, 4 pollers,
and a two-thread critical section deadlock or a null dereference), plus the
committed DemoCrash1 dump. Replaying them checks the collection, the parsing
and the report without a debugger; scenarios/thread_triage.yaml runs the same
tool against a real cdb.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from mcp.types import CallToolRequestParams

from mcp_windbg import server as server_module
from mcp_windbg import thread_triage
from mcp_windbg.debug_session import MAX_RETAINED_LINES

TRANSCRIPTS = Path(__file__).parent / "thread_triage"


class Replay:
    """A session that answers from a recorded transcript, in order."""

    def __init__(self, name: str):
        self.calls = json.loads((TRANSCRIPTS / f"{name}.json").read_text(encoding="utf-8"))
        self.sent = []

    def send_command(self, command, timeout=None):
        assert self.calls, f"unexpected extra command {command!r}"
        call = self.calls.pop(0)
        # The commands must match what was recorded: this is what proves
        # collect() still drives cdb the way the transcript was taken.
        assert command == call["command"]
        self.sent.append(command)
        return call["output"]


def _triage(name: str):
    session = Replay(name)
    report = thread_triage.triage_threads(session, timeout=60)
    assert session.calls == [], "commands recorded but never sent"
    return session, _LAST[0], report


_LAST = [None]
_real_render = thread_triage.render


@pytest.fixture(autouse=True)
def _keep_triage(monkeypatch):
    def render(triage):
        _LAST[0] = triage
        return _real_render(triage)
    monkeypatch.setattr(thread_triage, "render", render)


# --- the deadlock dump ---------------------------------------------------------------

def test_deadlock_cycle_is_found_from_lock_owners_and_waiters():
    _, triage, _ = _triage("deadlock")
    assert triage.deadlocks == [[39, 40]]
    assert triage.waits_for[39].name == "thread_triage_demo!g_ledgerLock"
    assert triage.waits_for[40].name == "thread_triage_demo!g_accountsLock"
    owners = {s.name: s.owner_tid for s in triage.critical_sections}
    assert set(owners) == {"thread_triage_demo!g_accountsLock", "thread_triage_demo!g_ledgerLock"}


def test_deadlock_report_puts_the_cycle_first_and_collapses_idle_threads():
    _, triage, report = _triage("deadlock")
    assert report.startswith("## Thread triage: 41 threads, 7 groups, 28 idle")
    assert "### Deadlock" in report
    assert "(39 -> 40 -> 39)" in report
    worth_a_look = report.split("### Threads worth a look", 1)[1].split("### Idle", 1)[0]
    assert worth_a_look.index("1 thread (39)") < worth_a_look.index("6 threads (29-34)")
    assert "> thread_triage_demo!TransferFunds" in report
    assert "27 x idle thread pool worker" in report
    assert "`!cs -s " in report


def test_a_dump_without_an_exception_is_treated_as_a_hang_not_a_crash():
    _, triage, report = _triage("deadlock")
    # Thread 0 only wrote the dump; it must not be presented as the culprit.
    assert triage.event_thread is None
    assert "### Event" not in report
    assert "No exception in this dump" in report
    assert "1 x the break that took the dump (last event)" in report


def test_srw_waiters_are_grouped_without_inventing_an_owner():
    _, triage, _ = _triage("deadlock")
    srw = [g for g in triage.groups if g.state == "srw_wait"]
    assert len(srw) == 1 and [t.index for t in srw[0].threads] == list(range(29, 35))
    assert any("do not record their owner" in note for note in srw[0].notes)
    holder = next(g for g in triage.groups if g.threads[0].index == 28)
    assert any("candidate holder" in note for note in holder.notes)


def test_stacks_are_read_in_bounded_batches_without_moving_the_session():
    session, _, _ = _triage("deadlock")
    stack_commands = [c for c in session.sent if " kn " in c and c.startswith(".echo")]
    assert len(stack_commands) == 2  # 41 threads, 30 per batch
    # Line information is on for the triage and off again at the end.
    assert session.sent[0] == ".lines -e" and session.sent[-1] == ".lines -d"
    # Reading another thread's locals makes it current; the last thing that
    # command does is make the original thread (0) current again.
    switching = [c for c in session.sent if re.search(r"(^|; )~\d+s;", c)]
    assert switching and all(c.endswith("; ~0s") for c in switching)
    assert ".cxr" not in session.sent  # no exception context was selected


# --- the crash dump ---------------------------------------------------------------

def test_crash_report_leads_with_the_exception_stack():
    session, triage, report = _triage("crash")
    assert triage.event_thread.index == 39
    assert triage.event_code == "c0000005"
    assert "### Event: Access violation (c0000005) on thread 39" in report
    exception = report.split("Stack at the exception (`.ecxr`)", 1)[1].split("###", 1)[0]
    assert exception.index("> thread_triage_demo!ParseRecord") < exception.index("> thread_triage_demo!ImportRecords")
    # .ecxr selected the exception context, so it was reset straight after.
    assert session.sent[session.sent.index(".ecxr") + 2] == ".cxr"
    assert triage.deadlocks == []


def test_your_frames_carry_file_line_and_the_null_argument():
    _, _, report = _triage("crash")
    exception = report.split("Stack at the exception (`.ecxr`)", 1)[1].split("###", 1)[0]
    assert re.search(r"> thread_triage_demo!ParseRecord  \(.*thread-triage-demo\.cpp:\d+\)", exception)
    # The argument that crashed it, read from the exception context's frame.
    after = exception.split("ParseRecord", 1)[1].split("> thread_triage_demo!ImportRecords", 1)[0]
    assert "struct Record * record = 0x00000000`00000000" in after
    assert "thread_triage_demo: " in report and "built " in report


# --- degraded inputs ----------------------------------------------------------------

def test_without_ntdll_symbols_lock_analysis_is_skipped_and_said_so():
    _, triage, report = _triage("deadlock-no-ntdll-symbols")
    assert triage.deadlocks == []
    assert "ntdll symbols are missing" in report
    # Grouping still works on the exported names.
    assert "27 x idle thread pool worker" in report
    cs = [g for g in triage.groups if g.state == "cs_wait"]
    assert sorted(t.index for g in cs for t in g.threads) == [39, 40]


def test_missing_application_symbols_are_reported():
    _, triage, report = _triage("democrash1")
    assert triage.thread_count == 1
    assert "No symbols for DemoCrash1" in report
    assert "> DemoCrash1" in report


# --- parsing details -----------------------------------------------------------------

def test_a_waiter_is_only_tied_to_a_section_that_is_actually_held():
    held = {"7ff79c59d410": thread_triage.CriticalSection("app!b", "7ff79c59d410", "106c")}
    line = ("00000080`29fffdb0 00007ff9`b052df82     : 00007ff7`9c59d410 00000252`252c0901 "
            "00000000`00000000 00000000`00000000 : ntdll!RtlpEnterCriticalSectionContended+0x1ef")
    assert thread_triage.parse_lock_wait([line], held).name == "app!b"
    stale = line.replace("00007ff7`9c59d410", "00007ff7`11111111")
    assert thread_triage.parse_lock_wait([stale], held) is None


def test_cycles_are_reported_once_and_chains_are_not_cycles():
    a, b, c = (thread_triage.CriticalSection(n, n, None) for n in "abc")
    owners = {"a": 1, "b": 2, "c": 3}
    assert thread_triage._find_cycles({1: b, 2: a}, owners) == [[1, 2]]
    assert thread_triage._find_cycles({1: b, 2: c}, owners) == []
    assert thread_triage._find_cycles({1: b, 2: c, 3: a}, owners) == [[1, 2, 3]]


def test_frames_keep_spaces_and_drop_debugger_messages():
    frame = thread_triage._frame
    f = frame("01 00000089`882ff780 00007ff6`84187567     app!ParseRecord+0x1a [D:\\src\\app.cpp @ 124]")
    assert (f.number, f.name, f.source) == (1, "app!ParseRecord", "D:\\src\\app.cpp:124")
    f = frame("0a (Inline Function) --------`-------- app!std::_Func_impl_no_alloc<<lambda_1>,void>::_Do_call [c:\\vc\\functional @ 822]")
    assert (f.number, f.name) == (10, "app!std::_Func_impl_no_alloc<<lambda_1>,void>::_Do_call")
    f = frame("01 00000004`0e2ff768 00007ffa`fcc8b66f     dbgcore!TraceLoggingRegister_EventRegister_2U <PERF> (dbgcore+0x108)")
    assert f.name == "dbgcore!TraceLoggingRegister_EventRegister_2U"
    assert frame("*** WARNING: Unable to verify checksum for app.exe") is None
    assert frame("        ^ Illegal thread error in '~1 kn 48'") is None
    assert frame(" # Child-SP          RetAddr               Call Site") is None


def test_variables_drop_locations_debugger_messages_and_overlong_values():
    lines = [
        "01 00000089`882ff780 00007ff6`84187567     app!ParseRecord+0x1a [D:\\src\\app.cpp @ 124]",
        "00000089`882ff7b0 struct Record * record = 0x00000000`00000000",
        "@rcx              int count = 0n5",
        "Unable to enumerate locals, Win32 error 0n87",
        "00000089`882ff7c0 char [4096] buffer = \"" + "x" * 500 + "\"",
    ]
    out = thread_triage.parse_variables(lines)
    assert out[:2] == ["struct Record * record = 0x00000000`00000000", "int count = 0n5"]
    assert len(out) == 3 and out[2].endswith(" ...") and len(out[2]) <= thread_triage.MAX_VALUE_CHARS + 4


def test_thread_ranges_are_compressed():
    assert thread_triage._ranges([5, 1, 2, 3, 7, 8]) == "1-3, 5, 7-8"


def test_a_batch_stays_under_the_retention_cap():
    assert thread_triage.BATCH_SIZE * (thread_triage.STACK_DEPTH + 3) < MAX_RETAINED_LINES


def test_hundreds_of_threads_are_read_in_batches():
    class Many:
        def __init__(self):
            self.sent = []

        def send_command(self, command, timeout=None):
            self.sent.append(command)
            if command == "~":
                return [f"  {i}  Id: 10.{i + 100:x} Suspend: 0 Teb: 00000080`2777c000 Unfrozen" for i in range(250)]
            if command.startswith(".echo"):
                out = []
                for part in command.split("; "):
                    if part.startswith(".echo"):
                        out.append(part[len(".echo "):])
                    else:
                        out += [
                            " # Child-SP          RetAddr               Call Site",
                            "00 00000080`29cff6a8 00007ff9`b05f0fb4     ntdll!NtWaitForWorkViaWorkerFactory+0x14",
                            "01 00000080`29cff6b0 00007ff9`ad918d61     ntdll!TppWorkerThread+0x2df",
                        ]
                return out
            if command == ".ecxr":
                return ["Minidump doesn't have an exception context"]
            return []

    session = Many()
    report = thread_triage.triage_threads(session, timeout=60)
    triage = _LAST[0]
    assert len([c for c in session.sent if " kn " in c]) == 9  # ceil(250 / 30)
    assert triage.thread_count == 250
    assert len(triage.groups) == 1 and len(triage.groups[0].threads) == 250
    assert "250 x idle thread pool worker" in report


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
async def test_the_tool_returns_the_report_for_a_cdb_session(handler):
    server_module._sessions["cdb-0123abcd"] = {"session": Replay("deadlock"), "kind": "cdb", "label": "dump"}
    result = await handler(None, CallToolRequestParams(name="triage_threads", arguments={"session_id": "cdb-0123abcd"}))
    assert "### Deadlock" in result.content[0].text


@pytest.mark.anyio
async def test_the_tool_runs_init_commands_an_open_held_back(handler):
    replay = Replay("democrash1")
    replay.calls.insert(0, {"command": ".symfix", "output": []})
    server_module._sessions["cdb-0123abcd"] = {
        "session": replay, "kind": "cdb", "label": "remote", "pending_init": [".symfix"],
    }
    result = await handler(None, CallToolRequestParams(name="triage_threads", arguments={"session_id": "cdb-0123abcd"}))
    assert result.content[0].text.startswith("### Initialization")
    assert "pending_init" not in server_module._sessions["cdb-0123abcd"]


@pytest.mark.anyio
async def test_the_tool_rejects_kernel_and_unknown_sessions(handler):
    server_module._sessions["kd-0123abcd"] = {"session": object(), "kind": "kd", "label": "kernel"}
    with pytest.raises(server_module.MCPError, match="is a kd session"):
        await handler(None, CallToolRequestParams(name="triage_threads", arguments={"session_id": "kd-0123abcd"}))
    with pytest.raises(server_module.MCPError, match="Unknown session_id"):
        await handler(None, CallToolRequestParams(name="triage_threads", arguments={"session_id": "cdb-ffffffff"}))
