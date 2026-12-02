"""Record triage_threads and raw debugger output on each evaluation dump.

    python eval/ab/probe.py <cases dir> <out dir>

For every case: the triage transcript (a test fixture) and its report, then a
probe of what the code around each of your frames does (`ub` before each call
site, `uf` of each function), `!heap -s`, and the exception context's code.
"""
import json
import re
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


def probe(case: Path, out: Path):
    dump = case / f"{case.name}.dmp"
    symbols = f"{case};{MS}"
    session = CDBSession(dump_path=str(dump), symbols_path=symbols, timeout=900)
    recorder = Recorder(session)
    try:
        report = thread_triage.triage_threads(recorder, 900)
    except Exception:
        report = "TRIAGE FAILED\n" + traceback.format_exc()
    (out / f"{case.name}.json").write_text(json.dumps(recorder.calls, indent=1), encoding="utf-8")
    (out / f"{case.name}.report.md").write_text(report, encoding="utf-8")

    extra = Recorder(session)
    send = lambda c: extra.send_command(c, timeout=900)  # noqa: E731
    threads = thread_triage.parse_threads(send("~"))
    frames = set()
    for t in threads:
        for line in send(f"~{t.index} kn 30"):
            m = re.search(r"\b((?:scenarios|codec|shield|plugin)(?:!\S+|\+0x[0-9a-f]+))", line)
            if m:
                frames.add(m.group(1).split(" ")[0])
    functions = sorted({f.split("+")[0] if "!" in f else f for f in frames})
    for frame in sorted(frames):
        send(f"ub {frame} L8")
    for function in functions[:40]:
        send(f"uf {function}")
    send(".ecxr; r; uf @$ip; .cxr")
    send("!heap -s")
    send("!dh -i scenarios")
    send("lm")
    send(".ecxr; kn; dps @rsp L40; .cxr")
    send(".ecxr; !address @$ip; .cxr")
    send("!analyze -v")
    send(".exr -1")
    send("!runaway 7")
    send("!chkimg -d -v scenarios")
    send("!locks")
    send("!cs -l -o -s")
    session.shutdown()
    (out / f"{case.name}.probe.json").write_text(json.dumps(extra.calls, indent=1), encoding="utf-8")


def main():
    cases, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for case in sorted(p for p in cases.iterdir() if p.is_dir()):
        print(f"== {case.name}", flush=True)
        try:
            probe(case, out)
        except Exception:
            (out / f"{case.name}.error.txt").write_text(traceback.format_exc(), encoding="utf-8")


if __name__ == "__main__":
    main()
