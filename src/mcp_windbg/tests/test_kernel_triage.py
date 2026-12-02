"""Kernel triage against kd transcripts recorded from real blue screens.

Each fixture in `kernel_triage/` is every command the triage sent to kd on one dump, with
what kd printed, recorded from dumps of a Windows Server 2022 guest that a test driver
(`examples/kernel-scenarios/fabnet.c`) crashed or hung. Replaying it is strict: a command
the recording does not have fails the test, so a change in what the triage asks for shows
up here and the fixture gets recorded again.
"""
import json
from pathlib import Path

import pytest

from mcp_windbg import kernel_triage as kt

FIXTURES = Path(__file__).parent / "kernel_triage"


class Replay:
    def __init__(self, name: str):
        self.outputs = {}
        for call in json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8")):
            self.outputs.setdefault(call["command"], call["output"])

    def send_command(self, command, timeout=None):
        if command not in self.outputs:
            raise AssertionError(f"not in the recording: {command!r}")
        return self.outputs[command]


def _report(name: str) -> str:
    return kt.triage_kernel(Replay(name), 30)


_EXPECTED = {
    "irql-kernel": ["Pageable memory touched at DISPATCH_LEVEL",
                    "`fabnet!DrainQueue` takes the spin lock `fabnet!g_queueLock` (`KeAcquireSpinLockRaiseToDpc`, fabnet.c:124)",
                    "calls `fabnet!LogEvent` (fabnet.c:128)", "pool type 0x1"],
    "irql-mini": ["`fabnet!DrainQueue` takes the spin lock `fabnet!g_queueLock`"],
    "stale-kernel": ["Fix `fabnet!ResetRing`", "contosoflt (another vendor's driver: no PDB)",
                     "which is not mapped (`!pte`: not valid)", "loaded from `fabnet!g_ring`",
                     "passes `fabnet!g_ring` to `MmUnmapLockedPages`", "set in `fabnet!MapRing` (fabnet.c:214)"],
    "stale-mini": ["Fix `fabnet!ResetRing`", "does not clear `fabnet!g_ring` afterwards"],
    "bitflip-kernel": ["Not a bug in your source", "`fabnet!RateFor` (fffff801`43b31910) with one bit flipped (0x400000)",
                       "00 in the file, 40 in memory (one bit), inside that call instruction"],
    "bitflip-mini": ["Not a bug in your source", "with one bit flipped (0x400000)"],
    "poolover-kernel": ["A pool block's header was overwritten before it was freed",
                        "`fabnet!TrimCache` (fabnet.c:98) frees ffffc002`423173c0",
                        "holds 0x40 bytes", "`fabnet!g_banner`", "fabnet!BuildFrame"],
    "poolover-mini": ["holds 0x40 bytes", "`fabnet!g_banner`", "fabnet!BuildFrame"],
    "deadlock-kernel": ["no hardware reported an error", "Deadlock:",
                        "holds `fabnet!g_routeLock` and waits for `fabnet!g_statsLock` in `fabnet!UpdateRoutes+0x40` (fabnet.c:150)",
                        "holds `fabnet!g_statsLock` and waits for `fabnet!g_routeLock` in `fabnet!PublishStats+0x40` (fabnet.c:162)"],
    "deadlock-mini": ["no hardware reported an error", "This minidump cannot show the hang"],
}


@pytest.mark.parametrize("name", sorted(_EXPECTED))
def test_each_kernel_dump_opens_with_its_cause(name):
    report = _report(name)
    for text in _EXPECTED[name]:
        assert text in report, f"{name}: missing {text!r}\n{report}"
    # The cause comes before the stack.
    assert report.index("### Stack") > report.index("\n- ")


def test_parse_locks_finds_owner_and_exclusive_waiters():
    lines = [
        "Resource @ fabnet!g_routeLock (0xfffff8021faf3460)    Exclusively owned",
        "    NumberOfSharedWaiters = 4",
        "     Threads: ffffc504eb6b3040-01<*> ffffc504ec122040-01    ",
        "     Threads Waiting On Exclusive Access:",
        "              ffffc504eb6b6040       ",
    ]
    [r] = kt.parse_locks(lines)
    assert (r.name, r.owner, r.waiters, r.shared_waiters) == (
        "fabnet!g_routeLock", "ffffc504eb6b3040", ["ffffc504eb6b6040"], 4)


def test_a_cycle_needs_every_owner_to_wait():
    assert kt._resource_cycle({"a": "t1", "b": "t2"}, {"t1": "b", "t2": "a"}) == ["t1", "t2"]
    assert kt._resource_cycle({"a": "t1", "b": "t2"}, {"t1": "b"}) == []
