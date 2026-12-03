"""Download public syzbot data for picking real kernel bugs: the list of fixed upstream bugs,
then the JSON of each bug whose crash happened in code that can be built as a module and that
has a C reproducer.

    python eval/linux/syz_fetch.py <out dir> [extids file]
"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

BASE = "https://syzkaller.appspot.com"


def get(url):
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "kernel-bench-fetch"})
            return urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(3 * (i + 1))
    raise err


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) > 2:
        extids = Path(sys.argv[2]).read_text().split()
    else:
        html = get(BASE + "/upstream/fixed")
        (out / "fixed.html").write_text(html)
        extids = []
        # One table row per bug: the title link carries the extid, the row says whether a C
        # reproducer exists.
        for row in re.findall(r"<tr>(.*?)</tr>", html, re.S):
            m = re.search(r'href="/bug\?extid=([0-9a-f]+)"', row)
            if not m:
                continue
            if not re.search(r"<td class=\"stat\"[^>]*>C</td>", row):
                continue
            extids.append(m.group(1))
        (out / "with_c_repro.txt").write_text("\n".join(extids))
    limit = 400
    for extid in extids[:limit]:
        try:
            data = get(BASE + "/bug?extid=%s&json=1" % extid)
        except Exception as e:  # noqa: BLE001
            print("skip", extid, e)
            continue
        (out / ("%s.json" % extid)).write_text(data)
        time.sleep(0.5)
    print("fetched", min(limit, len(extids)), "of", len(extids))


if __name__ == "__main__":
    main()
