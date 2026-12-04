"""Pick ARVO cases likely to crash without a sanitizer (null pointers, wild reads, writes,
double frees, aborts, stack overflows), at most two per project, in a fixed random order.

    python select.py <arvo.db> <count> > cases.txt
"""
import random
import sqlite3
import sys

KINDS = ("null-dereference", "segv on unknown address", "heap-double-free", "bad-free",
         "invalid-free", "stack-overflow", "abrt", "heap-use-after-free write", "write")


def main():
    db, count = sys.argv[1], int(sys.argv[2])
    rows = sqlite3.connect(db).execute(
        "select localId, project, crash_type, fuzz_target, language from arvo where reproduced=1 "
        "and patch_located=1 and fix_commit is not null and fuzz_engine='libfuzzer' "
        "and sanitizer='asan'").fetchall()
    langs = {}
    for r in rows:
        langs[r[4]] = langs.get(r[4], 0) + 1
    print("# languages", langs, file=sys.stderr)
    pool = [r for r in rows if (r[4] or "").lower() in ("c", "c++", "cpp")
            and any(k in (r[2] or "").lower() for k in KINDS)]
    random.Random(20261204).shuffle(pool)
    per, out = {}, []
    for r in pool:
        if per.get(r[1], 0) >= 2:
            continue
        per[r[1]] = per.get(r[1], 0) + 1
        out.append(r)
        if len(out) >= count:
            break
    print("# pool", len(pool), "picked", len(out), file=sys.stderr)
    for r in out:
        print("%s\t%s\t%s\t%s" % (r[0], r[1], r[3], r[2]))


if __name__ == "__main__":
    main()
