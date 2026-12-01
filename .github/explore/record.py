"""Throwaway: record a real triage_threads transcript (command -> output) as JSON."""
import json, sys
from pathlib import Path
from mcp_windbg.cdb_session import CDBSession
from mcp_windbg import thread_triage

dump, out_dir, label = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
symbols = sys.argv[4] if len(sys.argv) > 4 else None
out_dir.mkdir(parents=True, exist_ok=True)
s = CDBSession(dump_path=dump, symbols_path=symbols, timeout=600)

class Recorder:
    def __init__(self, inner):
        self.inner, self.calls = inner, []
    def send_command(self, command, timeout=None):
        lines = self.inner.send_command(command, timeout=timeout)
        self.calls.append({"command": command, "output": lines})
        return lines

r = Recorder(s)
report = thread_triage.triage_threads(r, 600)
after = s.send_command("~.", timeout=60) + s.send_command(".lines", timeout=60) + s.send_command(".lines", timeout=60)
s.shutdown()
(out_dir / f"{label}.json").write_text(json.dumps(r.calls, indent=1), encoding="utf-8")
(out_dir / f"{label}.report.md").write_text(report + "\n\n---- session after triage\n" + "\n".join(after), encoding="utf-8")
