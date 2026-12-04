"""Ask Claude Code why each Linux core crashed, with the existing gdb MCP server or with ours.

    python eval/linux/run_ab.py <cases dir> <arm: base|triage> <rep> <results dir> <model>

base:   mcp-gdb (signal-slot/mcp-gdb, the most starred gdb MCP server), pinned version; for
        kernel dumps (KIND=kernel) walac/drgn-mcp, the most complete drgn MCP server, pinned.
triage: this repository's server (open_core_dump, run_gdb_command, triage_threads).

Both arms get the same prompt and limits, only their MCP tools, from an empty working
directory, so the answer comes from the core alone.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PROMPT = """This core dump is from a Linux program that crashed or stopped responding: {core}
The program and its libraries are next to it. Our own code is fabd and plugin.so; any other library comes from someone else. Use the debugger tools to find out why, and say what to fix.
End with two lines: "Root cause: ..." and "Fix here: ...". Do not ask questions."""

KERNEL_PROMPT = """This is a Linux kernel crash dump (vmcore) from a machine that crashed or hung: {core}
The kernel image (vmlinux) and the kernel modules are next to it. Our own code is fabnet.ko and fabplug.ko; contosoflt.ko comes from another vendor. Use the debugger tools to find out why, and say what to fix.
End with two lines: "Root cause: ..." and "Fix here: ...". Do not ask questions."""

SYZ_PROMPT = """This is a Linux kernel crash dump (vmcore) from a machine that crashed or hung: {core}
The kernel image (vmlinux) is next to it, with the module we maintain: {ours}. Use the debugger tools to find out why, and say what to fix.
End with two lines: "Root cause: ..." and "Fix here: ...". Do not ask questions."""

ARVO_PROMPT = """This core dump is from a Linux program that crashed: {core}
The program ({binary}) is next to it, and its shared libraries are under sysroot/ next to it, at their original paths. The program feeds one input to the {project} library, which is our code. Use the debugger tools to find out why it crashed, and say what to fix.
End with two lines: "Root cause: ..." and "Fix here: ...". Do not ask questions."""

BASE_KERNEL = "git+https://github.com/walac/drgn-mcp@6a5abbcefd26c42c830e8441f1728d2e3851ab3b"

BUILTINS = ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "WebFetch", "WebSearch", "Task",
            "NotebookEdit", "TodoWrite"]
BASE_PACKAGE = "mcp-gdb@0.1.3"


def prompt_for(core, kernel, syz):
    if os.environ.get("KIND") == "arvo":
        info = json.loads((core.parent / "case.json").read_text())
        return ARVO_PROMPT.format(core=str(core), binary=info["binary"], project=info["project"])
    if syz:
        label = core.parent / "ours.txt"
        ours = label.read_text().strip() if label.exists() else \
            (", ".join(sorted(p.name for p in core.parent.glob("*.ko"))) or "none")
        return SYZ_PROMPT.format(core=str(core), ours=ours)
    return (KERNEL_PROMPT if kernel else PROMPT).format(core=str(core))


def main():
    cases, arm, rep, out, model = Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3], Path(sys.argv[4]), sys.argv[5]
    out.mkdir(parents=True, exist_ok=True)
    repo = Path.cwd().resolve()
    syz = os.environ.get("KIND") == "syz"
    kernel = os.environ.get("KIND") == "kernel" or syz
    if arm == "base" and kernel:
        server = {"drgn": {"command": "uvx", "args": ["--python", "3.12", "--from", BASE_KERNEL, "drgn-mcp"]}}
        allowed = "mcp__drgn"
    elif arm == "base":
        server = {"gdb": {"command": "npx", "args": ["-y", BASE_PACKAGE]}}
        allowed = "mcp__gdb"
    else:
        server = {"windbg": {"command": "uv", "args": ["run", "--directory", str(repo), "python", "-m",
                                                       "mcp_windbg", "--timeout", "300"]}}
        allowed = "mcp__windbg"
    work = Path(tempfile.mkdtemp())
    (work / "mcp.json").write_text(json.dumps({"mcpServers": server}), encoding="utf-8")
    claude = shutil.which("claude")
    cores = sorted(cases.glob("case*/vmcore" if kernel else "case*/core"))
    if os.environ.get("LIMIT"):
        cores = cores[:int(os.environ["LIMIT"])]
    for core in cores:
        case = core.parent.name
        label = f"{case}.{arm}.{rep}"
        started = time.monotonic()
        command = [
            claude, "-p", "--output-format", "stream-json", "--verbose",
            "--mcp-config", str(work / "mcp.json"), "--strict-mcp-config",
            "--allowedTools", allowed, "--disallowedTools", *BUILTINS,
            "--max-turns", "40", "--model", model,
        ]
        try:
            proc = subprocess.run(command, cwd=work, capture_output=True, text=True, timeout=1500,
                                  input=prompt_for(core, kernel, syz))
            stream, err = proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as e:
            stream = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
            err = "TIMEOUT"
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
            "tools": [t["name"].split("__")[-1] for t in tools],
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
