"""Open real dumps in the dump viewer and screenshot each of its views.

    python eval/crash-map/view_check.py <kind> <out dir> <dump or case dir>...

For each dump: start the viewer's server, ask every API once (threads, a stack, a frame's
variables, memory, modules, a console command) and record what came back in summary.jsonl,
then let eval/crash-map/appshot.js click through the page and take screenshots.
"""
import json
import subprocess
import sys
import time
import traceback
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from draw import find_dump  # noqa: E402

from mcp_windbg import viewer  # noqa: E402

MS = r"srv*C:\symcache*https://msdl.microsoft.com/download/symbols"
COMMAND = {"cdb": "k", "kd": "!thread", "gdb": "info threads", "drgn": "prog['jiffies']"}


WINDBG = ["k", "~", "r", "u", "dv", "lm", "dps @rsp L4", "!address @rsp"]


def post(url, token, command):
    req = urllib.request.Request(url.split("/?")[0] + "/api/command", data=json.dumps({"command": command}).encode(),
                                 headers={"X-Token": token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read())


def get(url, token, path):
    req = urllib.request.Request(url.split("/?")[0] + path, headers={"X-Token": token})
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read())


def one(kind, target, out):
    dump = find_dump(kind, target)
    name = dump.parent.name if dump.parent.name.startswith("case") or dump.stem in ("core", "vmcore") else dump.stem
    symbols = f"{dump.parent};{MS}" if kind in ("cdb", "kd") else None
    exe = None
    if kind == "gdb":
        exe = next((str(x) for x in dump.parent.iterdir() if x.is_file() and x.stat().st_mode & 0o111
                    and x.name != "core" and not x.suffix), None)
    started = time.monotonic()
    backend = viewer.open_backend(str(dump), kind, [str(dump.parent)], symbols, exe)
    try:
        model = backend.crash_map()
        server, url = viewer.start(backend)
        token = url.split("t=")[1]
        row = {"kind": kind, "case": name, "ok": True}
        threads = get(url, token, "/api/threads")
        row["threads"] = len(threads)
        first = next((t for t in threads if t.get("event")), threads[0] if threads else None)
        if first:
            stack = get(url, token, f"/api/stack?thread={first['id']}")
            row["stack"] = [f["name"] for f in stack[:8]]
            frame = next((f for f in stack if f.get("user")), stack[0] if stack else None)
            if frame:
                q = f"thread={first['id']}&frame={frame['n']}"
                row["vars"] = get(url, token, f"/api/vars?{q}")[:8]
                try:
                    row["registers"] = get(url, token, f"/api/registers?{q}")[:6]
                except Exception as e:
                    row["registers"] = f"error {e}"
                try:
                    d = get(url, token, f"/api/disassembly?{q}")
                    cur = d.get("current")
                    row["disasm"] = {"lines": len(d["lines"]), "current": cur,
                                     "at": d["lines"][cur] if cur is not None else d["lines"][:3]}
                except Exception as e:
                    row["disasm"] = f"error {e}"
        row["reports"] = {}
        for r in get(url, token, "/api/reports"):
            t0 = time.monotonic()
            try:
                text = get(url, token, f"/api/report?id={r['id']}")["output"]
                row["reports"][r["id"]] = {"chars": len(text), "s": round(time.monotonic() - t0, 1),
                                           "head": text[:240], "tail": text[-300:]}
            except Exception as e:
                row["reports"][r["id"]] = f"error {e}"
        row["console"] = {}
        for cmd in WINDBG:
            try:
                res = post(url, token, cmd)
                row["console"][cmd] = {"ran": res.get("ran"), "out": res["output"][:200]}
            except Exception as e:
                row["console"][cmd] = f"error {e}"
        address = (model.get("memory") or {}).get("base")
        mods = get(url, token, "/api/modules")
        row["modules"] = len(mods)
        if not address:
            address = next((m["start"] for m in mods if m.get("kind") == "yours" and m.get("start")), None) or \
                next((m["start"] for m in mods if m.get("start")), "0x0")
        mem = get(url, token, f"/api/memory?address={address}&length=128")
        row["memory"] = {"address": address, "bytes": mem.get("length"), "about": mem.get("about"),
                         "marks": [m["role"] for m in mem.get("marks", [])]}
        row["seconds"] = round(time.monotonic() - started, 1)
        shots = subprocess.run(["node", str(Path(__file__).with_name("appshot.js")), url,
                                str(out / f"app-{kind}-{name}"), address, COMMAND[kind]],
                               capture_output=True, text=True, timeout=900)
        row["page_errors"] = (shots.stdout + shots.stderr).strip()[-600:]
        server.shutdown()
        return row
    finally:
        backend.close()


def main():
    kind, out, targets = sys.argv[1], Path(sys.argv[2]), sys.argv[3:]
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "viewer.jsonl", "a", encoding="utf-8") as summary:
        for target in targets:
            print(f"== {kind} {target}", flush=True)
            try:
                row = one(kind, target, out)
            except BaseException as e:
                row = {"kind": kind, "case": Path(target).name, "ok": False,
                       "error": f"{type(e).__name__}: {e}"[:2000], "trace": traceback.format_exc()[-3000:]}
            print(json.dumps(row, ensure_ascii=False)[:2000], flush=True)
            summary.write(json.dumps(row, ensure_ascii=False) + "\n")
            summary.flush()


if __name__ == "__main__":
    main()
