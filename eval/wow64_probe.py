"""Try ways to read 32-bit stacks from a WOW64 dump; save every output."""
import json
import sys
from pathlib import Path

from mcp_windbg.cdb_session import CDBSession

MS = r"srv*C:\symcache*https://msdl.microsoft.com/download/symbols"
VARIANTS = {
    "effmach": [".effmach x86", "~1 kn 10", "~44 kn 10", "lm m scenarios", ".effmach amd64"],
    "effmach_reload": [".effmach x86", ".reload", "~1 kn 10", "~44 kn 10", ".effmach amd64"],
    "sw": ["!wow64exts.sw", "~1 kn 10", "~44 kn 10", "!wow64exts.sw"],
    "load_sw": [".load wow64exts", "!sw", "~1 kn 10", "~44 kn 10", "!sw"],
    "k32": ["~1 !wow64exts.k 10", "~44 !wow64exts.k 10"],
}
out = {}
for dump in sys.argv[2:]:
    for name, commands in VARIANTS.items():
        s = CDBSession(dump_path=dump, symbols_path=f"{sys.argv[1]};{MS}", timeout=300)
        out[f"{Path(dump).stem}:{name}"] = [
            {"command": c, "output": s.send_command(c, timeout=300)} for c in commands
        ]
        s.shutdown()
Path("results/wow64_probe.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
