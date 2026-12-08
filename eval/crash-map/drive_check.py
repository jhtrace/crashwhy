"""Drive a dump through the MCP server the way an assistant would, with the viewer open.

    python eval/crash-map/drive_check.py <kind> <out dir> <dump or case dir>

Opens the dump with the server's own open tool, shows it with open_viewer, runs a command,
puts a finding on the page, moves the page to the stopped thread and to memory, and reads
viewer_state back, while eval/crash-map/drivewatch.js watches the page and screenshots it.
Writes drive.jsonl with what each step returned and what the page showed.
"""
import asyncio
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from draw import find_dump  # noqa: E402

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

MS = r"srv*C:\symcache*https://msdl.microsoft.com/download/symbols"
COMMAND = {"cdb": ("run_cdb_command", {"command": "kn 10"}), "kd": ("run_kd_command", {"command": "kn 10"}),
           "gdb": ("run_gdb_command", {"command": "bt 10"}),
           "drgn": ("run_drgn_command", {"code": "prog.crashed_thread().stack_trace()"})}


def api(url, path):
    base, token = url.split("/?t=")
    with urllib.request.urlopen(urllib.request.Request(base + path, headers={"X-Token": token}), timeout=600) as r:
        return json.loads(r.read())


async def main():
    kind, out, target = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
    out.mkdir(parents=True, exist_ok=True)
    dump = find_dump(kind, target)
    row = {"kind": kind, "dump": str(dump)}
    import os
    exe = os.environ.get("MCP_WINDBG_SERVER_EXE")  # drive a built mcp-windbg.exe instead
    extra = ["--symbols-path", MS] if kind in ("cdb", "kd") else []
    params = StdioServerParameters(command=exe, args=extra) if exe else \
        StdioServerParameters(command=sys.executable, args=["-m", "mcp_windbg", *extra])
    row["server"] = exe or "python -m mcp_windbg"
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            text = lambda res: "\n".join(c.text for c in res.content if getattr(c, "text", None))  # noqa: E731
            if kind == "cdb":
                res = await s.call_tool("open_cdb_dump", {"dump_path": str(dump)})
            elif kind == "kd":
                res = await s.call_tool("open_kd_dump", {"dump_path": str(dump)})
            elif kind == "gdb":
                exe = next((str(x) for x in dump.parent.iterdir() if x.is_file() and x.stat().st_mode & 0o111
                            and x.name != "core" and not x.suffix), None)
                res = await s.call_tool("open_core_dump", {"core_path": str(dump), **({"executable_path": exe} if exe else {})})
            else:
                res = await s.call_tool("open_vmcore", {"vmcore_path": str(dump)})
            sid = re.search(r"\b((?:cdb|kd|gdb|drgn)-[0-9a-f]{8})\b", text(res)).group(1)
            res = await s.call_tool("open_viewer", {"session_id": sid, "open_browser": False,
                                                    "source_dirs": [str(dump.parent)]})
            url = re.search(r"(http://\S+)", text(res)).group(1)
            row["open_viewer"] = text(res).splitlines()[0][:200]
            watch = subprocess.Popen(["node", str(Path(__file__).with_name("drivewatch.js")), url,
                                      str(out / f"drive-{kind}-{dump.parent.name}")], stdout=subprocess.PIPE, text=True)
            threads = api(url, "/api/threads")
            event = next((t for t in threads if t.get("event")), threads[0])
            stack = api(url, f"/api/stack?thread={event['id']}")
            frame = next((f for f in stack if f.get("user")), stack[0])
            await asyncio.sleep(8)
            name, args = COMMAND[kind]
            res = await s.call_tool(name, {"session_id": sid, **args})
            row["command_error"] = bool(res.is_error)
            res = await s.call_tool("viewer_note", {
                "session_id": sid, "title": f"The stop is in {frame['function']}", "evidence": "dump",
                "text": f"Frame {frame['n']} of {event['title']}.", "thread": event["id"], "frame": frame["n"]})
            row["note"] = text(res)
            await asyncio.sleep(3)
            res = await s.call_tool("viewer_show", {"session_id": sid, "view": "thread", "thread": event["id"],
                                                    "frame": frame["n"], "message": "Where it stopped"})
            row["show"] = text(res)
            await asyncio.sleep(10)
            row["state"] = json.loads(text(await s.call_tool("viewer_state", {"session_id": sid})))
            res = await s.call_tool("viewer_show", {"session_id": sid, "view": "report", "report": "analyze",
                                                    "message": "The automatic analysis"})
            await asyncio.sleep(20)
            try:
                row["page"] = json.loads(watch.communicate(timeout=300)[0].strip().splitlines()[-1])
            except Exception as e:
                row["page"] = f"error {e}"
            close = {"cdb": "close_cdb_session", "kd": "close_kd_session", "gdb": "close_gdb_session",
                     "drgn": "close_vmcore_session"}[kind]
            await s.call_tool(close, {"session_id": sid})
    looking = row["state"].get("looking_at", {})
    page = row["page"] if isinstance(row["page"], dict) else {}
    row["ok"] = (not row["command_error"] and isinstance(looking, dict) and looking.get("thread") == str(event["id"])
                 and looking.get("frame") == frame["n"] and page.get("notes") == 1 and page.get("commands", 0) >= 1
                 and not page.get("errors"))
    print(json.dumps(row))
    with open(out / "drive.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


asyncio.run(main())
