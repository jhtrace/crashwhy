"""Shuffle the Windows ARVO crashes into caseNN dirs: caseNN.dmp, the exe, its PDB, case.json.
    python make_wincases.py <wbin dir> <meta.json> <status.txt> <cases dir> <key dir>"""
import json, random, shutil, sys
from pathlib import Path
wbin, meta, status, cases, key = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()), sys.argv[3], Path(sys.argv[4]), Path(sys.argv[5])
ids = [l.split()[0] for l in open(status) if l.split()[1].startswith("crashed")]
random.Random(20261205).shuffle(ids)
cases.mkdir(parents=True, exist_ok=True); key.mkdir(parents=True, exist_ok=True)
k = {}
for n, lid in enumerate(ids, 1):
    c = cases / ("case%02d" % n); c.mkdir(exist_ok=True)
    src = wbin / lid
    exe = next(src.glob("*.exe"))
    shutil.copy(src / "crash.dmp", c / (c.name + ".dmp"))
    shutil.copy(exe, c / exe.name)
    shutil.copy(exe.with_suffix(".pdb"), c / exe.with_suffix(".pdb").name)
    (c / "case.json").write_text(json.dumps({"exe": exe.name, "project": meta[lid]["project"]}))
    k[c.name] = lid
(key / "winkey.json").write_text(json.dumps(k, indent=1))
print(k)
