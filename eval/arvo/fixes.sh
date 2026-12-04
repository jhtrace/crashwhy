#!/bin/bash
# Fetch each pick's fix commit(s) as a patch, for grading: fixes.sh <meta.json> <picks> <out>
meta=$1; picks=$2; out=$3; mkdir -p "$out"
for id in $(grep -v '^#' "$picks" | awk '{print $1}'); do
  read -r repo fix < <(python3 -c "import json,sys;m=json.load(open(sys.argv[1]))[sys.argv[2]];print(m['repo_addr'],m['fix_commit'].replace(chr(10),' '))" "$meta" "$id")
  d=/tmp/fx/$(echo "$repo" | md5sum | cut -c1-8)
  [ -d "$d" ] || timeout 900 git clone -q --bare --filter=blob:none "$repo" "$d" || { echo "$id clone failed $repo" >> "$out/errors.txt"; continue; }
  for c in $fix; do
    git -C "$d" show --stat -p "$c" -- 2>/dev/null | head -c 60000 >> "$out/$id.patch" || echo "$id $c show failed" >> "$out/errors.txt"
  done
  echo "$id $(wc -c < "$out/$id.patch")"
done
