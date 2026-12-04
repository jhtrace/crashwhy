"""Open real dumps through the MCP server's own tools and draw each one's crash map.

    python eval/crash-map/draw.py <kind> <out dir> <dump or case dir>...

kind: cdb (Windows user-mode), kd (Windows kernel), gdb (Linux core), drgn (Linux vmcore).
Each dump gets <out>/<name>.html and a line in <out>/summary.jsonl: what the page shows
(title, steps by kind, the problem's module and thread, the memory picture) or why it failed.
"""
import asyncio
import json
import re
import sys
import time
import traceback
from pathlib import Path

from mcp.types import CallToolRequestParams

from mcp_windbg import server as server_module

OPEN = {"cdb": ("open_cdb_dump", "dump_path"), "kd": ("open_kd_dump", "dump_path"),
        "gdb": ("open_core_dump", "core_path"), "drgn": ("open_vmcore", "vmcore_path")}
CLOSE = {"cdb": "close_cdb_session", "kd": "close_kd_session", "gdb": "close_gdb_session",
         "drgn": "close_vmcore_session"}


def handler():
    captured = {}
    real = server_module.Server

    def record(*args, **kwargs):
        captured.update(kwargs)
        return real(*args, **kwargs)

    server_module.Server = record
    try:
        server_module._create_server()
    finally:
        server_module.Server = real
    return captured["on_call_tool"]


def find_dump(kind, path):
    p = Path(path)
    if p.is_file():
        return p
    pats = {"cdb": ["*.dmp"], "kd": ["*.dmp"], "gdb": ["core", "core.*", "*.core"], "drgn": ["vmcore", "*.vmcore"]}[kind]
    for pat in pats:
        hits = sorted(p.glob(pat))
        if hits:
            return hits[0]
    raise FileNotFoundError(f"no dump in {p}")


async def one(call, kind, target, out):
    dump = find_dump(kind, target)
    started = time.monotonic()
    name = dump.parent.name if dump.parent.name.startswith("case") or dump.stem in ("core", "vmcore") else dump.stem
    tool, arg = OPEN[kind]
    args = {arg: str(dump)}
    if kind in ("cdb", "kd"):
        # The runner has no _NT_SYMBOL_PATH: without Microsoft's symbols the system frames
        # (critical sections, heap, fail fast) cannot be read.
        args["symbols_path"] = f"{dump.parent};srv*C:\\symcache*https://msdl.microsoft.com/download/symbols"
        args["timeout_seconds"] = 900
    if kind == "gdb":
        exe = next((x for x in dump.parent.iterdir() if x.is_file() and x.stat().st_mode & 0o111
                    and x.name not in ("core",) and not x.suffix), None)
        if exe:
            args["executable_path"] = str(exe)
        args["timeout_seconds"] = 600
    opened = await call(None, CallToolRequestParams(name=tool, arguments=args))
    text = opened.content[0].text
    session = re.search(r"session_id: (\S+)", text).group(1)
    html = out / f"{kind}-{name}.html"
    (out / f"{kind}-{name}.open.txt").write_text(text, encoding="utf-8")
    try:
        if kind in ("cdb", "kd"):
            triage = await call(None, CallToolRequestParams(name="triage_threads", arguments={
                "session_id": session, "timeout_seconds": 900}))
            (out / f"{kind}-{name}.triage.md").write_text(triage.content[0].text, encoding="utf-8")
        drawn = await call(None, CallToolRequestParams(name="draw_crash_map", arguments={
            "session_id": session, "output_path": str(html), "source_dirs": [str(dump.parent)],
            "timeout_seconds": 900}))
    finally:
        try:
            await call(None, CallToolRequestParams(name=CLOSE[kind], arguments={"session_id": session}))
        except Exception:
            pass
    data = re.search(r'<script type="application/json" id="data">(.*?)</script>',
                     html.read_text(encoding="utf-8"), re.S).group(1).replace("<\\/", "</")
    model = json.loads(data)
    steps = model["steps"]
    system = model.get("system") or {}
    hot = system.get("hot") or {}
    return {
        "kind": kind, "case": name, "dump": str(dump), "html": html.name, "ok": True,
        "seconds": round(time.monotonic() - started, 1),
        "tool": drawn.content[0].text.splitlines()[:2],
        "title": model["title"], "towers": len(model["towers"]), "objects": len(model["objects"]),
        "links": len(model["links"]),
        "steps": {k: sum(1 for s in steps if s["evidence"] == k) for k in ("dump", "code", "inferred", "ai")},
        "order_beats": sum(1 for s in steps if (s["title"] or "").startswith("Likely order")),
        "hot_module": hot.get("module"), "hot_towers": len(hot.get("towers") or []),
        "crashed_thread": next((t["title"] for t in model["towers"] if t["event"]), None),
        "modules": [(m["name"], m["kind"]) for m in system.get("modules", [])][:12],
        "memory": (model.get("memory") or {}).get("kind"),
        "verdict": (system.get("verdict") or "")[:400],
        "sources_embedded": len(model.get("sources") or {}),
    }


async def main():
    kind, out, targets = sys.argv[1], Path(sys.argv[2]), sys.argv[3:]
    out.mkdir(parents=True, exist_ok=True)
    call = handler()
    with open(out / "summary.jsonl", "a", encoding="utf-8") as summary:
        for target in targets:
            print(f"== {kind} {target}", flush=True)
            try:
                row = await one(call, kind, target, out)
            except BaseException as e:  # one bad dump must not stop the rest
                row = {"kind": kind, "case": Path(target).name, "ok": False,
                       "error": f"{type(e).__name__}: {e}"[:2000], "trace": traceback.format_exc()[-3000:]}
            print(json.dumps(row, ensure_ascii=False)[:1500], flush=True)
            summary.write(json.dumps(row, ensure_ascii=False) + "\n")
            summary.flush()


if __name__ == "__main__":
    asyncio.run(main())
