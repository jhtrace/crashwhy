"""Ask Claude Code to find the root cause of each dump, with or without triage_threads.

    python eval/ab/run_ab.py <cases dir> <arm: base|triage> <rep> <results dir> <model>

Both arms get the same prompt, the same mcp-windbg server and the same limits;
the base arm cannot call triage_threads. Only the windbg MCP tools are allowed,
from an empty working directory, so the answer comes from the dump alone.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PROMPT = """A Windows program crashed or stopped responding, and this dump was taken: {dump}
Any symbol files (PDB) the program has are next to the dump. Open it with the windbg MCP tools (they run cdb.exe for you; you have no shell or file tools) and find the root cause.
Finish with a short answer in this form:
- Kind: crash or hang
- Threads: the thread(s) responsible
- Root cause: one or two sentences
- Fix here: the function and source line to change
- Evidence: the debugger output that shows it
Do not ask questions; work with what the dump holds."""

BUILTINS = ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "WebFetch", "WebSearch", "Task",
            "NotebookEdit", "TodoWrite"]


def main():
    cases, arm, rep, out, model = Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3], Path(sys.argv[4]), sys.argv[5]
    out.mkdir(parents=True, exist_ok=True)
    repo = Path.cwd().resolve()
    config = {"mcpServers": {"windbg": {
        "command": "uv",
        "args": ["run", "--directory", str(repo), "python", "-m", "mcp_windbg",
                 "--symbols-path", r"srv*C:\symcache*https://msdl.microsoft.com/download/symbols",
                 "--timeout", "300"],
    }}}
    work = Path(tempfile.mkdtemp())
    (work / "mcp.json").write_text(json.dumps(config), encoding="utf-8")
    disallowed = list(BUILTINS)
    if arm == "base":
        disallowed.append("mcp__windbg__triage_threads")
    claude = shutil.which("claude") or shutil.which("claude.cmd")
    dumps = sorted(cases.glob("case*/*.dmp"))
    if os.environ.get("LIMIT"):
        dumps = dumps[:int(os.environ["LIMIT"])]
    for dump in dumps:
        case = dump.parent.name
        label = f"{case}.{arm}.{rep}"
        started = time.monotonic()
        # The prompt goes through stdin: on Windows `claude` is a .cmd shim,
        # and cmd.exe cuts a command line at its first newline.
        command = [
            claude, "-p",
            "--output-format", "stream-json", "--verbose",
            "--mcp-config", str(work / "mcp.json"), "--strict-mcp-config",
            "--allowedTools", "mcp__windbg",
            "--disallowedTools", *disallowed,
            "--max-turns", "40", "--model", model,
        ]
        try:
            proc = subprocess.run(command, cwd=work, capture_output=True, text=True,
                                  encoding="utf-8", timeout=1500,
                                  input=PROMPT.format(dump=str(dump)))
            stream, err = proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as e:
            stream, err = (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or ""), "TIMEOUT"
        seconds = round(time.monotonic() - started, 1)
        (out / f"{label}.jsonl").write_text(stream, encoding="utf-8")
        tools, final = [], None
        for line in stream.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "assistant":
                for block in event.get("message", {}).get("content", []):
                    if block.get("type") == "tool_use":
                        tools.append({"name": block["name"], "input": block.get("input")})
            if event.get("type") == "result":
                final = event
        row = {
            "case": case, "arm": arm, "rep": rep, "seconds": seconds,
            "tool_calls": len(tools),
            "tools": [t["name"].replace("mcp__windbg__", "") for t in tools],
            "commands": [t["input"].get("command") for t in tools
                         if isinstance(t["input"], dict) and t["input"].get("command")],
            "turns": final.get("num_turns") if final else None,
            "cost_usd": final.get("total_cost_usd") if final else None,
            "usage": final.get("usage") if final else None,
            "answer": final.get("result") if final else None,
            "error": None if final else (err[-2000:] if err else "no result"),
        }
        (out / f"{label}.json").write_text(json.dumps(row, indent=1), encoding="utf-8")
        print(json.dumps({k: row[k] for k in ("case", "arm", "rep", "seconds", "tool_calls", "turns", "cost_usd")}), flush=True)


if __name__ == "__main__":
    main()
