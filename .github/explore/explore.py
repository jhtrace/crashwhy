"""Throwaway: record raw cdb output for the thread-triage parser fixtures."""
import os, sys
from pathlib import Path
from mcp_windbg.cdb_session import CDBSession

dump, out_dir, label = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
symbols = sys.argv[4] if len(sys.argv) > 4 else None
out_dir.mkdir(parents=True, exist_ok=True)
s = CDBSession(dump_path=dump, symbols_path=symbols, timeout=600)
cmds = [
    "~", ".lastevent", "|", "!locks", "!cs -l", "lmf", "!runaway 7",
    ".ecxr", "kc 48", ".cxr", "kc 48",
    "~0 kc 48", "~1 kc 48",
    ".echo ==T 2; ~2 kc 48; .echo ==T 3; ~3 kc 48; .echo ==T 99; ~99 kc 48",
    "~* kc 48", "~* kv 6", "!analyze -v",
]
with open(out_dir / f"{label}.txt", "w", encoding="utf-8") as f:
    for c in cmds:
        try:
            lines = s.send_command(c, timeout=600)
        except Exception as e:
            lines = [f"<<ERROR {e!r}>>"]
        f.write(f"\n######## {c}\n" + "\n".join(lines) + "\n")
s.shutdown()
