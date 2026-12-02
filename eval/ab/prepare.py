"""Copy the scenario program with opaque scenario names and no comments."""
import re
import sys
from pathlib import Path

NAMES = ["uaf", "heap", "overflow", "cppex", "nullcall", "abort", "hang", "spin", "orphan",
         "deadlock3", "cvwait", "chain", "starve", "race", "overrun",
         "vendorov", "hook", "unload", "stale", "uafgone",
         "poolcorrupt", "tpshutdown", "flagspin", "u8loop", "bitflip"]
src = Path("examples/thread-triage-scenarios.cpp").read_text(encoding="utf-8")
src = re.sub(r"//[^\n]*", "", src)  # comments describe each bug
for i, name in enumerate(NAMES, 1):
    src = src.replace(f'"{name}"', f'"k{i}"')
Path(sys.argv[1]).write_text(src, encoding="utf-8")
# run 3
