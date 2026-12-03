"""Run a share of the syzbot reproducers on the benchmark kernel and keep the dumps of the
ones that panic it.

    python run_shard.py <bzImage> <base initramfs.gz> <shard> <shards> <out dir>

For each candidate bug: download syzbot's JSON, C reproducer, crash report and the fixing
commit's patch, build the reproducer statically, boot the guest with it as the workload and
save a vmcore when the kernel panics. status.json lists every bug and what happened.
"""
import gzip
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

SYZ = "https://syzkaller.appspot.com"
HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parent.parent.parent / "examples" / "linux-kernel-scenarios" / "capture.py"


def get(url, binary=False):
    err = None
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "kernel-bench-fetch"})
            data = urllib.request.urlopen(req, timeout=60).read()
            return data if binary else data.decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(3 * (i + 1))
    raise err


def cpio_newc(name, data, mode=0o100755):
    def hdr(n, size, m):
        fields = [0, m, 0, 0, 1, 0, size, 0, 0, 0, 0, len(n) + 1, 0]
        return b"070701" + b"".join(b"%08x" % f for f in fields)
    out = bytearray()
    for n, d, m in ((name, data, mode), ("TRAILER!!!", b"", 0)):
        out += hdr(n, len(d), m) + n.encode() + b"\0"
        out += b"\0" * ((4 - len(out) % 4) % 4)
        out += d
        out += b"\0" * ((4 - len(out) % 4) % 4)
    return bytes(out)


def main():
    kernel, base, shard, shards, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), Path(sys.argv[5])
    out.mkdir(parents=True, exist_ok=True)
    extids = []
    for name in os.environ.get("CANDIDATES", "candidates.txt").split():
        extids += [x for x in (HERE / name).read_text().split() if x not in extids]
    mine = [x for k, x in enumerate(extids) if k % shards == shard]
    if os.environ.get("ONLY"):
        mine = [x for x in mine if x in os.environ["ONLY"].split()]
    base_bytes = Path(base).read_bytes()
    status = []
    for extid in mine:
        d = out / extid
        d.mkdir(exist_ok=True)
        row = {"extid": extid}
        try:
            bug = json.loads(get(SYZ + "/bug?extid=%s&json=1" % extid))
            (d / "bug.json").write_text(json.dumps(bug, indent=1))
            row["title"] = bug.get("title")
            since = os.environ.get("FIXED_AFTER")  # the kernel's release date: older fixes are in it
            if since and (bug.get("fix-time") or "9999") < since:
                row["status"] = "fixed before the kernel"
                status.append(row)
                continue
            crash = next((c for c in bug.get("crashes", []) if c.get("c-reproducer")), None)
            if not crash:
                row["status"] = "no C reproducer"
                status.append(row)
                continue
            (d / "repro.c").write_text(get(SYZ + crash["c-reproducer"]))
            (d / "report.txt").write_text(get(SYZ + crash["crash-report-link"]))
            fixes = bug.get("fix-commits") or []
            if fixes and fixes[0].get("hash"):
                try:
                    (d / "fix.patch").write_text(get("https://github.com/torvalds/linux/commit/%s.patch" % fixes[0]["hash"]))
                except Exception as e:  # noqa: BLE001
                    row["fix_error"] = str(e)
        except Exception as e:  # noqa: BLE001
            row["status"] = "fetch failed: %s" % e
            status.append(row)
            continue
        build = subprocess.run(["gcc", "-static", "-pthread", "-O1", "-w", "-o", str(d / "repro"),
                                str(d / "repro.c"), "-lrt"], capture_output=True, text=True)
        if build.returncode:
            row["status"] = "build failed"
            row["build"] = build.stderr[-800:]
            status.append(row)
            continue
        initrd = d / "initrd.gz"
        initrd.write_bytes(base_bytes + gzip.compress(cpio_newc("repro", (d / "repro").read_bytes())))
        started = time.time()
        env = dict(os.environ, QEMU_MEM=os.environ.get("QEMU_MEM", "1024"))
        cap = subprocess.run([sys.executable, str(CAPTURE), kernel, str(initrd), "0", str(d / "vmcore"),
                              os.environ.get("SYZ_TIMEOUT", "120")], capture_output=True, text=True, env=env)
        row["seconds"] = round(time.time() - started)
        initrd.unlink()
        (d / "repro").unlink()
        if cap.returncode == 0 and (d / "vmcore").exists():
            subprocess.run(["zstd", "-q", "--rm", "-T0", "-3", str(d / "vmcore")], check=True)
            row["status"] = "panic"
        else:
            row["status"] = "no panic"
            if (d / "vmcore").exists():
                (d / "vmcore").unlink()
        console = d / "vmcore.console.txt"
        if console.exists():
            text = console.read_text(errors="replace")
            row["panic"] = next((l for l in reversed(text.splitlines()) if "Kernel panic" in l), None)
            first = [l for l in text.splitlines() if any(k in l for k in (
                "BUG:", "WARNING:", "general protection", "Oops", "INFO: task", "kernel BUG",
                "divide error", "soft lockup"))]
            row["first"] = first[0] if first else None
        print(json.dumps(row), flush=True)
        status.append(row)
    (out / ("status-%d.json" % shard)).write_text(json.dumps(status, indent=1))


if __name__ == "__main__":
    main()
