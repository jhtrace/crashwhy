"""Run triage_threads on Windows dumps that open source projects publish as test data.

    python eval/public.py <results dir>

For each dump: the triage report and its transcript, and WinDbg's own
`!analyze -v` as the baseline to compare against.
"""
import json
import time
import traceback
import urllib.request
from pathlib import Path
import sys

from mcp_windbg import thread_triage
from mcp_windbg.cdb_session import CDBSession

MS = r"srv*C:\symcache*https://msdl.microsoft.com/download/symbols"
RAW = "https://raw.githubusercontent.com/{}/HEAD/{}"
DUMPS = [
    ("llvm/llvm-project", "lldb/test/API/functionalities/postmortem/minidump/fizzbuzz_no_heap.dmp"),
    ("llvm/llvm-project", "lldb/test/API/functionalities/postmortem/wow64_minidump/fizzbuzz_wow64.dmp"),
    ("llvm/llvm-project", "lldb/test/Shell/Minidump/Windows/Sigsegv/Inputs/sigsegv.dmp"),
    ("google/breakpad", "src/processor/testdata/minidump2.dmp"),
    ("google/breakpad", "src/processor/testdata/ascii_read_av.dmp"),
    ("google/breakpad", "src/processor/testdata/ascii_write_av.dmp"),
    ("google/breakpad", "src/processor/testdata/exec_av_on_stack.dmp"),
    ("google/breakpad", "src/processor/testdata/minidump_32bit_crash_addr.dmp"),
    ("rust-minidump/rust-minidump", "testdata/full-dump.dmp"),
    ("rust-minidump/rust-minidump", "testdata/simple-crashpad.dmp"),
    ("getsentry/relay", "tests/fixtures/windows.dmp"),
    ("getsentry/relay", "tests/integration/fixtures/native/electron.dmp"),
    ("getsentry/relay", "tests/integration/fixtures/native/electron_simple.dmp"),
    ("getsentry/relay", "tests/integration/fixtures/native/minidump.dmp"),
    ("getsentry/relay", "tests/integration/fixtures/native/annotations.dmp"),
    ("getsentry/sentry-native", "tests/fixtures/minidump.dmp"),
]


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    store = Path("public-dumps")
    store.mkdir(exist_ok=True)
    summary = []
    for repo, path in DUMPS:
        label = repo.split("/")[1] + "-" + Path(path).stem
        dump = store / f"{label}.dmp"
        row = {"label": label, "source": f"{repo}/{path}"}
        try:
            urllib.request.urlretrieve(RAW.format(repo, path), dump)
            row["bytes"] = dump.stat().st_size
            session = CDBSession(dump_path=str(dump), symbols_path=MS, timeout=600)
            calls = []

            class Recorder:
                def send_command(self, command, timeout=None):
                    lines = session.send_command(command, timeout=timeout)
                    calls.append({"command": command, "output": lines})
                    return lines

            started = time.monotonic()
            try:
                report = thread_triage.triage_threads(Recorder(), 600)
            except Exception:
                report = "TRIAGE FAILED\n" + traceback.format_exc()
            row["triage_s"] = round(time.monotonic() - started, 1)
            analyze = session.send_command("!analyze -v", timeout=600)
            session.shutdown()
            (out / f"{label}.report.md").write_text(report, encoding="utf-8")
            (out / f"{label}.json").write_text(json.dumps(calls, indent=1), encoding="utf-8")
            (out / f"{label}.analyze.txt").write_text("\n".join(analyze), encoding="utf-8")
        except Exception:
            row["error"] = traceback.format_exc()
        print(json.dumps(row), flush=True)
        summary.append(row)
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
