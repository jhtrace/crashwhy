"""Run triage_threads' analysis on each kernel case through kd, recording every command.

    python eval/kernel/probe_triage.py <cases dir> <out dir>
"""
import json
import sys
import time
import traceback
from pathlib import Path

from mcp_windbg import thread_triage
from mcp_windbg.kd_session import KDSession

MS = r"srv*C:\symcache*https://msdl.microsoft.com/download/symbols"


class Recorder:
    def __init__(self, inner):
        self.inner = inner
        self.calls = []

    def send_command(self, command, timeout=None):
        started = time.monotonic()
        lines = self.inner.send_command(command, timeout=timeout)
        self.calls.append({"command": command, "output": lines, "seconds": round(time.monotonic() - started, 2)})
        return lines

    def __getattr__(self, name):
        return getattr(self.inner, name)


def main():
    cases, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for case in sorted(p for p in cases.iterdir() if p.is_dir()):
        print(f"== {case.name}", flush=True)
        session = None
        try:
            session = KDSession(dump_path=str(case / f"{case.name}.dmp"), symbols_path=f"{case};{MS}", timeout=900)
            recorder = Recorder(session)
            try:
                report = thread_triage.triage_threads(recorder, 900)
            except Exception:
                report = "TRIAGE FAILED\n" + traceback.format_exc()
            (out / f"{case.name}.json").write_text(json.dumps(recorder.calls, indent=1), encoding="utf-8")
            (out / f"{case.name}.report.md").write_text(report, encoding="utf-8")
        except Exception:
            (out / f"{case.name}.error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        finally:
            if session is not None:
                try:
                    session.shutdown()
                except Exception:
                    pass


if __name__ == "__main__":
    main()
