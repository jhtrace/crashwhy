"""Pick the newest mainline release published before the cutoff date in cutoff.txt, so the
syzbot bugs fixed after that date are still in it. Prints "<version> <YYYY-MM-DD>".

    python pick_kernel.py
"""
import datetime
import re
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    cutoff = datetime.date.fromisoformat((HERE / "cutoff.txt").read_text().split()[0])
    best = None
    for major in ("v6.x", "v7.x", "v8.x"):
        try:
            req = urllib.request.Request("https://cdn.kernel.org/pub/linux/kernel/%s/" % major,
                                         headers={"User-Agent": "kernel-bench-fetch"})
            html = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001 - a major that does not exist yet
            continue
        for ver, day in re.findall(r'href="linux-(\d+\.\d+)\.tar\.xz">[^<]*</a>\s+(\d{2}-\w{3}-\d{4})', html):
            d = datetime.datetime.strptime(day, "%d-%b-%Y").date()
            if d < cutoff and (best is None or d > best[1]):
                best = (ver, d, major)
    print("%s %s %s" % (best[0], best[1].isoformat(), best[2]))


if __name__ == "__main__":
    main()
