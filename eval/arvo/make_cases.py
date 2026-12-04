"""Lay picked ARVO crashes out as agent cases: caseNN/{core, <program>, sysroot/, case.json}.

    python make_cases.py <collected dir> <meta.json> <picks file> <out dir>

case.json holds only what a user would know (the program and project name); the key
(case -> ARVO id, crash type, fix) goes to <out dir>/../key/arvokey.json.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path


def main():
    src, meta, picks, out = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()), Path(sys.argv[3]), Path(sys.argv[4])
    out.mkdir(parents=True, exist_ok=True)
    ids = [l.split()[0] for l in picks.read_text().splitlines() if l.strip() and not l.startswith("#")]
    key = {}
    for n, i in enumerate(ids, 1):
        case = out / ("case%02d" % n)
        shutil.copytree(src / i / "case", case, symlinks=True)
        subprocess.run(["zstd", "-q", "-d", "--rm", str(case / "core.zst"), "-o", str(case / "core")], check=True)
        binary = next(p.name for p in case.iterdir() if p.is_file() and p.name not in ("core",))
        m = meta[i]
        (case / "case.json").write_text(json.dumps({"binary": binary, "project": m["project"]}))
        key[case.name] = m
    (out.parent / "key").mkdir(exist_ok=True)
    (out.parent / "key" / "arvokey.json").write_text(json.dumps(key, indent=1))
    print(json.dumps({k: [v["localId"], v["project"], v["crash_type"]] for k, v in key.items()}, indent=1))


if __name__ == "__main__":
    main()
