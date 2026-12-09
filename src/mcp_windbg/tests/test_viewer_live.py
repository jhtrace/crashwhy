"""The dump viewer against a real cdb / kd, over its HTTP API.

test_viewer.py drives the page and the API with a fake backend. This drives the Windows
backend itself on the committed dumps, so what the page asks cdb and kd for, and how their
output is read back, is checked against the real engines.
"""

from __future__ import annotations

import json
import re
import urllib.request

import pytest

from e2e import harness
from mcp_windbg import viewer


def _get(base, path, token, data=None):
    req = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", "X-Token": token})
    with urllib.request.urlopen(req, timeout=900) as r:
        body = r.read()
        return json.loads(body) if r.headers.get("Content-Type", "").startswith("application/json") else body.decode()


def _serve(name, kernel):
    if not harness.cdb_available():
        pytest.skip("cdb.exe not found")
    dump = harness.dump_file(name)
    if not dump.exists():
        pytest.skip(f"{name} not present")
    backend = viewer.WindowsBackend(str(dump), [str(dump.parent)], str(dump.parent), kernel=kernel)
    server, url = viewer.start(backend)
    base, token = url.split("/?t=")
    return backend, server, base, token


def _stop(backend, server):
    server.shutdown()
    server.server_close()
    backend.close()


@pytest.mark.live
@pytest.mark.parametrize("name,kernel", [("DemoCrash1.exe.7088.dmp", False), ("KernelMiniDump.0xE2.dmp", True)])
def test_every_view_reads_the_real_dump(name, kernel):
    backend, server, base, token = _serve(name, kernel)
    try:
        info = _get(base, "/api/info", token)
        assert info["platform"] == ("windows-kernel" if kernel else "windows-user")

        page = _get(base, f"/?t={token}", token)
        assert "crashwhy" in page
        assert "Content-Security-Policy" in _get(base, "/map", token)

        threads = _get(base, "/api/threads", token)
        assert threads and all(t["id"] for t in threads)
        thread = next((t for t in threads if t.get("event")), threads[0])["id"]

        stack = _get(base, f"/api/stack?thread={thread}", token)
        assert stack and all("function" in f for f in stack)
        frame = stack[0]["n"]
        assert isinstance(_get(base, f"/api/vars?thread={thread}&frame={frame}", token), list)
        registers = _get(base, f"/api/registers?thread={thread}&frame={frame}", token)
        assert any(re.search(r"\b[re]?ip\b|\brip=|\beip=", r) for r in registers), registers
        disassembly = _get(base, f"/api/disassembly?thread={thread}&frame={frame}", token)
        assert disassembly["lines"]

        modules = _get(base, "/api/modules", token)
        assert modules and all(m["name"] for m in modules)
        # The stack is in every dump, mini or full; module images are not in a minidump.
        sp = next(m.group(1) for r in registers for m in [re.search(r"\b[re]sp=([0-9a-f`]+)", r)] if m)
        memory = _get(base, f"/api/memory?address=0x{sp.replace('`', '')}&length=64", token)
        assert memory["bytes"] and memory["about"]

        assert _get(base, "/api/command", token, data={"command": "? 1+1"})["output"].strip()
        assert isinstance(_get(base, "/api/map", token), dict)
        assert _get(base, "/api/notes", token) == []

        reports = _get(base, "/api/reports", token)
        assert any(r["id"] == "analyze" for r in reports)
        assert _get(base, "/api/report?id=analyze", token)["output"].strip()
    finally:
        _stop(backend, server)
