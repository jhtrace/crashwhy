"""triage_threads, replayed against recorded cdb sessions.

Each ``thread_triage/*.json`` file is a real transcript: every command
``thread_triage.collect`` sent to cdb.exe, with the output cdb returned. They
were recorded from dumps that ``examples/thread-triage-demo.cpp`` wrote (40
threads: 27 idle pool workers, 6 SRW lock waiters and their holder, 4 pollers,
and a two-thread critical section deadlock or a null dereference), plus the
committed DemoCrash1 dump. The ``scenario-*`` transcripts come from
``examples/thread-triage-scenarios.cpp`` (built as scenarios.exe), crashed
under Windows Error Reporting or dumped from outside by cdb. Replaying them checks the collection, the parsing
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
    assert ".lines -e" in session.sent[:3] and session.sent[-1] == ".lines -d"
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

# --- thread-triage-scenarios.cpp dumps: crashes through WER, hangs dumped from outside ---------
# 45 threads of service-like background (an idle pool, pollers, completion port
# and shutdown waiters) plus one fault. "mini" is a WER minidump or `.dump /mhtu`,
# "full" a WER full dump or `.dump /ma`.

def _scenario(name: str):
    return _triage(f"scenario-{name}")


def test_an_unhandled_cpp_exception_is_named_with_its_type_and_message():
    _, triage, report = _scenario("x64-cppex-full")
    assert triage.event_description == "Fail fast (__fastfail)"
    assert "abort() or std::terminate (FATAL_APP_EXIT), not a buffer overrun" in report
    assert ('Unhandled C++ exception of type std::runtime_error (catchable as std::exception), '
            'what(): "config file missing: C:\\no-such-dir\\app.ini"') in report
    assert "Security check failure" not in report


def test_a_cpp_exception_in_a_minidump_keeps_its_type_and_says_the_message_is_gone():
    for name in ("x64-cppex-mini", "x86-cppex-mini"):
        _, _, report = _scenario(name)
        assert "Unhandled C++ exception of type std::runtime_error (catchable as std::exception); " \
               "its message is on the heap" in report
        assert "Win32 error" not in report


def test_abort_is_not_reported_as_a_buffer_overrun():
    _, _, report = _scenario("x64-abort-mini")
    assert "Fail fast code 0x7 FAST_FAIL_FATAL_APP_EXIT" in report
    assert "> scenarios!CheckInvariant" in report and "int value = 0n41" in report


def test_a_wild_read_names_the_variable_that_held_the_pointer():
    _, _, report = _scenario("x64-uaf-mini")
    assert re.search(r"It tried to read address [0-9a-f]{16}\.", report)
    assert "That is the value of `session` in scenarios!NotifyClosed." in report


def test_a_call_through_null_says_so():
    _, _, report = _scenario("x64-nullcall-mini")
    assert "It tried to execute address 0000000000000000." in report
    assert "The instruction pointer is 0" in report


def test_heap_corruption_is_named_and_points_at_your_frame():
    _, _, report = _scenario("x64-heap-mini")
    assert "### Event: Heap corruption (c0000374)" in report
    assert "during a call from scenarios!FlushCache" in report


def test_recursion_is_collapsed_and_named():
    _, _, report = _scenario("x64-overflow-mini")
    assert "unbounded recursion" in report
    assert "x 71 (recursion)" in report
    assert report.count("scenarios!ParseNode") < 6


def test_background_waits_take_one_line_each_in_a_crash():
    _, _, report = _scenario("x64-uaf-mini")
    assert "None beyond the event thread" in report
    assert "- 5 x waiting for I/O completion in scenarios!CompletionLoop" in report
    assert "NtRemoveIoCompletion" not in report


def test_a_dump_taken_from_outside_ranks_the_main_thread_like_any_other():
    _, triage, report = _scenario("x64-hang-mini")
    assert triage.event_thread is None and "### Event" not in report
    assert "taken from outside while the process ran" in report
    # main holds the SRW lock and waits on a worker: it is the one candidate holder,
    # and the five identical shutdown waiters are not.
    holders = [g for g in triage.groups if any("candidate holder" in n for n in g.notes)]
    assert [[t.index for t in g.threads] for g in holders] == [[0]]


def test_a_minidump_without_the_lock_list_still_names_the_lock_from_the_waiters():
    _, triage, report = _scenario("x64-spin-mini")
    assert "does not hold the critical section list" in report
    assert "threads 45-49 wait for critical section scenarios!g_statsLock (read from its stack" in report
    first = triage.groups[0]
    assert [t.index for t in first.threads] == [44]
    assert any("a candidate owner" in n for n in first.notes)


def test_with_the_lock_list_the_owner_ranks_above_its_waiters():
    _, triage, report = _scenario("x64-spin-full")
    assert [t.index for t in triage.groups[0].threads] == [44]
    assert "thread 44 owns critical section scenarios!g_statsLock" in report
    assert "threads 45-49 wait for scenarios!g_statsLock, owned by thread 44" in report


def test_waits_on_several_sections_in_a_minidump_hint_at_a_deadlock():
    _, triage, report = _scenario("x64-deadlock3-mini")
    assert len(triage.unverified_locks) == 3
    assert "That fits a lock-order deadlock, but this dump cannot show who owns them." in report


def test_a_lock_whose_owner_exited_is_called_orphaned():
    _, _, report = _scenario("x64-orphan-full")
    assert "threads 44-47 wait for scenarios!g_registryLock" in report
    assert "(an orphaned lock)" in report
    # The code says which function leaves it held.
    assert "scenarios!RegisterPlugin takes it and never releases it" in report


class _Machine:
    def __init__(self, effmach, modules):
        self.answers = {".effmach": effmach, "lm m wow64cpu": modules}

    def send_command(self, command, timeout=None):
        return self.answers[command]


def test_a_wow64_dump_is_detected_and_not_switched():
    wow = ["start             end                 module name",
           "00000000`77430000 00000000`7743a000   wow64cpu   (pdb symbols)   c:\\x\\wow64cpu.pdb"]
    assert thread_triage._machine(_Machine(["Effective machine: x64 (AMD64)"], wow), 5) == (8, True)
    assert thread_triage._machine(_Machine(["Effective machine: x64 (AMD64)"], ["start end module name"]), 5) == (8, False)
    assert thread_triage._machine(_Machine(["Effective machine: x86 compatible (x86)"], []), 5) == (4, False)


def test_exception_record_fields_are_parsed():
    record = thread_triage.parse_exception_record([
        "ExceptionAddress: 0000000000000000",
        "   ExceptionCode: c0000005 (Access violation)",
        "NumberParameters: 2",
        "   Parameter[0]: 0000000000000008",
        "   Parameter[1]: 0000000000000000",
        "Attempt to execute non-executable address 0000000000000000",
    ])
    assert record.code == "c0000005" and record.access == "execute"
    assert record.access_address == "0000000000000000" and len(record.parameters) == 2
    sub = thread_triage.parse_exception_record(["Subcode: 0x7 FAST_FAIL_FATAL_APP_EXIT"])
    assert sub.subcode == "0x7" and sub.subcode_name == "FAST_FAIL_FATAL_APP_EXIT"


def test_type_names_are_demangled():
    assert thread_triage._demangle_type(".?AVruntime_error@std@@") == "std::runtime_error"
    assert thread_triage._demangle_type(".?AUmy_error@@") == "my_error"
    assert thread_triage._demangle_type("weird") == "weird"


# --- found on public dumps (Breakpad, LLVM, Sentry test data) --------------------------

def test_unsymbolized_frames_keep_their_offset_and_are_not_called_recursion():
    frame = thread_triage._frame("00 0012fe80 0040838d     crashme+0xa6cd")
    assert frame.name == "crashme+0xa6cd"
    assert thread_triage._frame("01 0012fe80 0040838d     ntdll!RtlUserThreadStart+0x2c").name == "ntdll!RtlUserThreadStart"
    lines = thread_triage._render_frames(["app+0x10"] * 3, lambda f: True)
    assert lines == ["  > app+0x10  x 3"]


def test_fill_patterns_are_explained():
    assert "buffer overflow" in thread_triage._fill_pattern("41414141")
    assert "use after free" in thread_triage._fill_pattern("00000000`feeefeee")
    assert "never set" in thread_triage._fill_pattern("cccccccc")
    assert thread_triage._fill_pattern("0000014128c60000") is None


def test_modules_of_other_products_are_not_your_code():
    modules = {
        "crashme": r"D:\crashme\Debug\crashme.exe",
        "sophos_detoured": r"C:\Program Files (x86)\Sophos\Sophos Anti-Virus\sophos_detoured.dll",
        "plugin": r"D:\crashme\Debug\plugins\plugin.dll",
    }
    assert thread_triage._third_party(modules) == ["sophos_detoured"]
    installed = {
        "game": r"C:\Program Files\Game\game.exe",
        "engine": r"C:\Program Files\Game\bin\engine.dll",
        "overlay": r"C:\Program Files\Overlay\hook64.dll",
    }
    assert thread_triage._third_party(installed) == ["overlay"]
    assert thread_triage._third_party({"a": r"C:\Program Files\x\a.dll"}) == []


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



@pytest.mark.anyio
async def test_an_unknown_session_id_names_the_open_ones(handler):
    # An assistant that opens a dump and triages it in one turn may guess the id.
    server_module._sessions["cdb-0123abcd"] = {"session": object(), "kind": "cdb", "label": "dump"}
    with pytest.raises(server_module.MCPError, match="Open cdb sessions: `cdb-0123abcd`"):
        await handler(None, CallToolRequestParams(name="triage_threads", arguments={"session_id": "latest"}))


def test_the_likely_cause_comes_first_with_the_line_to_check():
    _, _, report = _scenario("x64-orphan-full")
    top = report.split("### Most likely cause", 1)[1].split("###", 1)[0]
    assert report.index("### Most likely cause") < report.index("### Threads worth a look")
    assert "An orphaned lock" in top and "scenarios!RegisterPlugin takes it (" in top


# The hard cases of the A/B evaluation: each report opens with the cause.
_LIKELY = {
    "x64-race-mini": ["A race on `scenarios!g_config`", "scenarios!ReloadConfig (", "app.cpp:433)"],
    "x64-race-mini-nopdb": ["A race on `scenarios+0x1abe0`", "the store of 0 is in scenarios+0x9100"],
    "x64-overrun-full": ["A heap overrun: scenarios!BuildPacket passes `scenarios!g_packet` (a 48-byte block)", "to strcpy ("],
    "x64-overrun-full-nopdb": ["A heap overrun: scenarios+0x9130 passes `scenarios+0x1bc18` (a 48-byte block)"],
    "x64-vendorov-full": ["A heap overrun in another module: scenarios!DecodeIncoming passes `scenarios!g_frame`",
                          "to codec!Codec_DecodeFrame (", "passes 64 (0x40) as argument 4"],
    "x64-vendorov-full-nopdb": ["A heap overrun in another module: scenarios+0x93f0 passes `scenarios+0x1bc38`",
                                "to codec!Codec_DecodeFrame, and passes 64 (0x40) as argument 4"],
    "x64-hook-full": ["The crash is inside shield", "scenarios!OpenLog (", "import of CreateFileW",
                      "points to shield+0x1000"],
    "x64-unload-mini": ["Code ran in plugin.dll after it was unloaded", "thread pool timer callback"],
    "x64-uafgone-mini": ["Use after free", "`scenarios!g_userSession`", "scenarios!CloseSession frees what it points to ("],
    "x64-stale-mini-nopdb": ["Use after free", "`scenarios+0x1bc48` in scenarios+0xa990",
                             "scenarios+0x9eb0 frees what it points to"],
    "x64-orphan-mini-nopdb": ["An orphaned lock", "scenarios+0x90b0 takes it"],
    "x64-starve-mini-nopdb": ["Thread pool starvation", "the loop at scenarios+0x94bc calls each task through "
                              "a pointer (`call qword ptr [rax+10h]`)", "Thread 0 waits at the same place"],
    "x64-chain-400-mini-nopdb": ["A deadlock through locks and events", "waits for handle `scenarios+0x1cc48`",
                                 "waits for critical section `scenarios+0x1cc20`",
                                 "waits for SRW lock `scenarios+0x1cc18`"],
    "x64-poolcorrupt-mini": ["A value your code writes as data was followed as a pointer", "0x454e4f44 (\"DONE\"",
                             "`scenarios!g_poolHead`", "scenarios!FinishOrder stores exactly that value (",
                             "right after calling scenarios!ReleaseOrder"],
    "x64-poolcorrupt-mini-nopdb": ["scenarios+0x96e0 stores exactly that value, right after calling scenarios+0xa0a0"],
    "x64-tpshutdown-mini": ["thread 0 in scenarios!StopJobs (", "waits in WaitForThreadpoolWorkCallbacks",
                            "thread 44 in scenarios!ProcessJob (", "critical section `scenarios!g_jobLock`",
                            "Do not wait for thread pool callbacks while holding a lock"],
    "x64-tpshutdown-mini-nopdb": ["waits in WaitForThreadpoolWorkCallbacks", "critical section `scenarios+0x1dce0`"],
    "x64-flagspin-mini-nopdb": ["A busy wait that never ends: threads 44, 45, 46", "`scenarios+0x1cbc8`",
                                "Only scenarios+0x99a0 sets it, and no thread is in it now"],
    "x64-flagspin-mini": ["A busy wait that never ends", "scenarios!WaitForCatalog (", "`scenarios!g_catalogReady`",
                          "Only scenarios!LoadCatalog ("],
    "x64-u8loop-mini": ["A loop that cannot end: thread 44 is running scenarios!CompactIndex (",
                        "an 8-bit register (`inc r8b`)"],
    "x64-bitflip-full": ["The code in memory is not the code in the file", "scenarios!ComputeTax+d",
                         "a single bit", "not from your source"],
}


@pytest.mark.parametrize("name", sorted(_LIKELY))
def test_the_hard_cases_open_with_their_cause(name):
    _, _, report = _scenario(name)
    top = report.split("### Most likely cause", 1)[1].split("\n###", 1)[0]
    for text in _LIKELY[name]:
        assert text in top, (name, text, top)


def test_unloaded_modules_are_read_apart_from_loaded_ones():
    lines = ["start             end                 module name",
             "00007ff6`5db20000 00007ff6`5db42000   scenarios  D:\\cases\\scenarios.exe",
             "", "Unloaded modules:", "00007ffd`dac50000 00007ffd`dac5d000   plugin.dll"]
    assert thread_triage.parse_unloaded(lines) == [("plugin.dll", 0x7FFDDAC50000, 0x7FFDDAC5D000)]
    assert list(thread_triage.parse_modules(lines)) == ["scenarios"]
