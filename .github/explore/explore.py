"""Throwaway: record raw cdb output for drill-down ideas (source lines, locals, dx)."""
import sys
from pathlib import Path
from mcp_windbg.cdb_session import CDBSession

dump, out_dir, label = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
symbols = sys.argv[4] if len(sys.argv) > 4 else None
mode = sys.argv[5] if len(sys.argv) > 5 else "deadlock"
out_dir.mkdir(parents=True, exist_ok=True)
s = CDBSession(dump_path=dump, symbols_path=symbols, timeout=600)
if mode == "crash":
    cmds = [".lines -e", ".ecxr", "kc 10", "kn 10", "kP 10", ".frame 1", "dv /t /v", ".frame 2", "dv /t /v",
            "dx -r1 @$curthread.Stack.Frames[1].LocalVariables", "dx -r2 @$curthread.Stack.Frames[1].Parameters",
            "dx -r1 @$curthread.Stack.Frames[1].Attributes", ".cxr", "~39 kc 5", ".lines -d"]
else:
    cmds = [".lines -e", "~39 kc 10", "~39 kn 10", "~39 kP 10", "~39s", ".frame 4", "dv /t /v",
            "dx -r1 @$curthread.Stack.Frames[4].Attributes", "dx -r2 @$curthread.Stack.Frames[4].Parameters",
            "dx @$cursession.Processes.First().Threads.Count()",
            "dx -g @$curprocess.Threads.Select(t => new { Id = t.Id, Top = t.Stack.Frames.First().ToDisplayString() }).Take(5)",
            "~0s", ".lines -d", "~39 kc 3"]
with open(out_dir / f"{label}.txt", "w", encoding="utf-8") as f:
    for c in cmds:
        try:
            lines = s.send_command(c, timeout=600)
        except Exception as e:
            lines = [f"<<ERROR {e!r}>>"]
        f.write(f"\n######## {c}\n" + "\n".join(lines) + "\n")
s.shutdown()
