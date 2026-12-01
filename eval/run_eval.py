"""Run triage_threads over every evaluation dump and keep transcript, report and timing.

    python eval/run_eval.py <dumps dir> <builds dir> <results dir>

Each dump runs with the app's PDBs and Microsoft symbols ("sym"). The x64 mini dumps
also run with Microsoft symbols only ("nopdb"), the way a release build without its
PDBs reaches a developer.
"""
import json
import sys
import time
import traceback
from pathlib import Path

from mcp_windbg import thread_triage
from mcp_windbg.cdb_session import CDBSession

MS = r"srv*C:\symcache*https://msdl.microsoft.com/download/symbols"


class Recorder:
    def __init__(self, inner):
        self.inner, self.calls = inner, []

    def send_command(self, command, timeout=None):
        started = time.monotonic()
        lines = self.inner.send_command(command, timeout=timeout)
        self.calls.append({"command": command, "output": lines,
                           "seconds": round(time.monotonic() - started, 2)})
        return lines


def run(dump, symbols, label, out_dir):
    started = time.monotonic()
    session = CDBSession(dump_path=str(dump), symbols_path=symbols, timeout=900)
    opened = time.monotonic() - started
    recorder = Recorder(session)
    try:
        report = thread_triage.triage_threads(recorder, 900)
    except Exception:
        report = "TRIAGE FAILED\n" + traceback.format_exc()
    triaged = time.monotonic() - started - opened
    session.shutdown()
    (out_dir / f"{label}.json").write_text(json.dumps(recorder.calls, indent=1), encoding="utf-8")
    (out_dir / f"{label}.report.md").write_text(report, encoding="utf-8")
    slowest = sorted(recorder.calls, key=lambda c: -c["seconds"])[:3]
    return {
        "label": label, "open_s": round(opened, 1), "triage_s": round(triaged, 1),
        "commands": len(recorder.calls), "report_lines": report.count("\n") + 1,
        "slowest": [(c["command"][:60], c["seconds"]) for c in slowest],
    }


def main():
    dumps, builds, out_dir = (Path(a) for a in sys.argv[1:4])
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = []
    for dump in sorted(dumps.glob("*.dmp")):
        arch = dump.stem.split("-")[0]
        plans = [("sym", f"{builds / arch};{MS}")]
        if arch == "x64" and dump.stem.endswith("-mini"):
            plans.append(("nopdb", MS))
        for variant, symbols in plans:
            label = f"{dump.stem}.{variant}"
            print(f"== {label}", flush=True)
            try:
                row = run(dump, symbols, label, out_dir)
            except Exception:
                row = {"label": label, "error": traceback.format_exc()}
            print(json.dumps(row), flush=True)
            summary.append(row)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
