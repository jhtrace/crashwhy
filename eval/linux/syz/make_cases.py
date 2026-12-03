"""Turn picked syzbot dumps into agent cases.

    python make_cases.py <dumps dir> <kernel tree> <picks file> <out dir>

Each line of the picks file is "<extid> <module path in the tree, e.g. fs/nilfs2/nilfs2.ko>".
A case gets the vmcore, the vmlinux with debug info and that module with debug info; the
key (case -> bug, fix) goes to <out dir>/../key/syzkey.json so agents never see it.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def main():
    dumps, tree, picks, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
    out.mkdir(parents=True, exist_ok=True)
    key = {}
    lines = [l.split() for l in picks.read_text().splitlines() if l.strip() and not l.startswith("#")]
    for n, (extid, module) in enumerate(lines, 1):
        src = dumps / extid
        case = out / ("case%02d" % n)
        case.mkdir(exist_ok=True)
        subprocess.run(["zstd", "-q", "-d", "-f", str(src / "vmcore.zst"), "-o", str(case / "vmcore")], check=True)
        os.link(tree / "vmlinux", case / "vmlinux") if not (case / "vmlinux").exists() else None
        if module.startswith("auto:"):
            # auto:<fixed source file>: the module that file is linked into (its .mod lists
            # the objects), or built-in code when none is
            src_file = Path(module.split(":", 1)[1])
            obj = src_file.with_suffix(".o").name
            found = None
            for mod in sorted((tree / src_file.parent).glob("*.mod")):
                if obj in mod.read_text().split() or any(o.endswith("/" + obj) or o == obj
                                                         for o in mod.read_text().split()):
                    found = mod.with_suffix(".ko")
                    break
            module = str(found.relative_to(tree)) if found and found.exists() else "vmlinux:" + str(src_file.parent)
        if module.startswith("vmlinux:"):
            # Built-in code: no module file; say which part of the kernel is ours.
            sub = module.split(":", 1)[1]
            (case / "ours.txt").write_text("the %s code, built into vmlinux (%s)" % (Path(sub).name, sub))
        else:
            shutil.copy(tree / module, case / Path(module).name)
        bug = json.loads((src / "bug.json").read_text())
        fix = (bug.get("fix-commits") or [{}])[0]
        key[case.name] = {"extid": extid, "title": bug.get("title"), "fix": fix.get("title"),
                          "hash": fix.get("hash"), "module": module}
    keydir = out.parent / "key"
    keydir.mkdir(exist_ok=True)
    (keydir / "syzkey.json").write_text(json.dumps(key, indent=1))
    print(json.dumps(key, indent=1))


if __name__ == "__main__":
    main()
