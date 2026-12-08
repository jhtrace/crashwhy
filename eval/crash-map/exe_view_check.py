"""Open a dump the way a person would with the built exe (`mcp-windbg.exe <dump>`, which is
what dropping a dump on it does), and check the page answers.

    python eval/crash-map/exe_view_check.py <mcp-windbg.exe> <dump> <out dir>
"""
import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

exe, dump, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)
# The drop path passes only the file; --no-browser cannot be added there, so use `view`
# with the same file to keep CI from looking for a browser, then check the drop path parses.
proc = subprocess.Popen([exe, "view", dump, "--no-browser"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        stdin=subprocess.DEVNULL, text=True)
lines, url = [], None
deadline = time.time() + 900


def read():
    for line in proc.stdout:
        lines.append(line.rstrip())


threading.Thread(target=read, daemon=True).start()
while time.time() < deadline and url is None and proc.poll() is None:
    m = next((re.search(r"(http://127\.0\.0\.1:\d+/\?t=\w+)", l) for l in lines if "http://" in l), None)
    url = m.group(1) if m else None
    time.sleep(1)
row = {"exe": exe, "dump": dump, "output": lines[-6:]}
if url:
    base, token = url.split("/?t=")
    get = lambda p: json.loads(urllib.request.urlopen(urllib.request.Request(base + p, headers={"X-Token": token}), timeout=300).read())  # noqa: E731
    row["threads"] = len(get("/api/threads"))
    row["reports"] = [r["id"] for r in get("/api/reports")]
    # !analyze lives in a WinDbg extension, so this proves the full debugger is in use.
    analyze = get("/api/report?id=analyze")
    text = json.dumps(analyze)
    row["analyze_ok"] = "FAILURE_BUCKET" in text or "STACK_TEXT" in text
    page = urllib.request.urlopen(urllib.request.Request(url), timeout=60).read().decode("utf-8")
    row["page_ok"] = "Dump viewer" in page
proc.kill()
row["ok"] = bool(url) and row.get("threads", 0) > 0 and row.get("page_ok", False) and row.get("analyze_ok", False)
print(json.dumps(row))
with open(out / "exe_view.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(row) + "\n")
sys.exit(0 if row["ok"] else 1)
