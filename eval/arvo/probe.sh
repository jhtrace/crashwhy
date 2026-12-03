#!/bin/bash
# Probe ARVO: metadata releases, image layout, and a no-sanitizer rebuild of one case.
out=$1
echo "== ARVO-Meta releases"
curl -sSL https://api.github.com/repos/n132/ARVO-Meta/releases | python3 -c '
import json,sys
for r in json.load(sys.stdin)[:3]:
    print(r["tag_name"], r["published_at"])
    for a in r["assets"]: print("  ", a["name"], a["size"], a["browser_download_url"])'
curl -sSL https://api.github.com/repos/n132/ARVO-Meta/contents/ | python3 -c '
import json,sys
for e in json.load(sys.stdin): print(e["type"], e["name"], e.get("size"))'
for id in 42487096; do
  img=n132/arvo:$id-vul
  echo "== $img"
  docker pull -q $img && docker image ls $img
  docker run --rm $img bash -c 'which arvo; file $(which arvo); head -c 4000 $(which arvo); echo; ls / /out /src /tmp 2>&1 | head -80; env | grep -E "SANITIZER|FUZZ|PROJECT|CC|CFLAGS|ARCH" ' > $out/layout-$id.txt 2>&1
  cat $out/layout-$id.txt | head -150
  echo "== as shipped"
  timeout 300 docker run --rm $img arvo 2>&1 | tail -40
  echo "== SANITIZER=none rebuild then run"
  timeout 1800 docker run --rm -e SANITIZER=none --ulimit core=-1 $img bash -c '
    arvo compile >/tmp/c.log 2>&1; echo compile rc=$?; tail -20 /tmp/c.log
    ls -la /out | head; cat /proc/sys/kernel/core_pattern
    arvo; echo "run rc=$?"' 2>&1 | tail -60
done
