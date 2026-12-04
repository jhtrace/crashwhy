#!/bin/bash
# Rebuild one ARVO case without a sanitizer and keep the core dump if its PoC still crashes.
#   collect_one.sh <localId> <fuzz target> <out dir>
id=$1 target=$2 out=$3
img=n132/arvo:$id-vul
d=$out/$id; mkdir -p $d/cores; chmod 777 $d/cores
timeout 600 docker pull -q $img >/dev/null 2>&1 || { echo "$id pull failed"; return 0 2>/dev/null || exit 0; }
timeout 2400 docker run --rm --ulimit core=-1 -v $d/cores:/cores $img bash -c '
  eval "$(grep "^export " /bin/arvo | grep -v SANITIZER=)"
  export FUZZING_ENGINE=libfuzzer SANITIZER=none SANITIZER_FLAGS_none=
  # full debug info, as a RelWithDebInfo build would have (OSS-Fuzz keeps line tables only)
  export CFLAGS="${CFLAGS/-gline-tables-only/-g}" CXXFLAGS="${CXXFLAGS/-gline-tables-only/-g}"
  if ! compile >/tmp/c.log 2>&1; then
    # some build scripts accept only known sanitizers; coverage adds no memory checks
    export SANITIZER=coverage
    compile >/tmp/c.log 2>&1 || { echo "compile failed"; tail -5 /tmp/c.log; exit 0; }
  fi
  echo "built with $SANITIZER"
  bin=/out/'"$target"'
  [ -x "$bin" ] || bin=$(ls /out/* 2>/dev/null | while read f; do [ -x "$f" ] && file "$f" | grep -q ELF && echo $f; done | head -1)
  echo "binary $bin"
  cd /tmp; ulimit -c unlimited
  timeout 120 $bin -handle_segv=0 -handle_bus=0 -handle_abrt=0 -handle_ill=0 -handle_fpe=0 -rss_limit_mb=0 -timeout=0 /tmp/poc >/cores/run.log 2>&1
  echo "run rc=$?"
  if ls /cores/core.* >/dev/null 2>&1; then
    mkdir -p /cores/case/sysroot
    cp "$bin" /cores/case/
    for l in $(ldd "$bin" | grep -o "/[^ ]*"); do mkdir -p /cores/case/sysroot$(dirname $l); cp -L $l /cores/case/sysroot$l; done
    mv /cores/core.* /cores/case/core
    # for a Windows build of the same bug later: the input and the harness sources
    mkdir -p /cores/port; cp /tmp/poc /cores/port/poc
    cp /src/build.sh /cores/port/ 2>/dev/null; find /src -maxdepth 1 -type f \( -name "*.c" -o -name "*.cc" -o -name "*.cpp" -o -name "*.h" -o -name "*.sh" \) -exec cp {} /cores/port/ \;
  fi' > $d/log.txt 2>&1
docker rmi -f $img >/dev/null 2>&1; docker system prune -af >/dev/null 2>&1
sudo chown -R $(id -u) $d
if [ -f $d/cores/case/core ]; then
  mv $d/cores/case $d/case; mv $d/cores/port $d/port 2>/dev/null; mv $d/cores/run.log $d/ 2>/dev/null
  zstd -q --rm -T0 -3 $d/case/core
  echo "$id crash $(tail -1 $d/log.txt)"
else
  mv $d/cores/run.log $d/ 2>/dev/null
  echo "$id no-crash $(grep -E 'rc=|failed' $d/log.txt | tr '\n' ' ')"
fi
rm -rf $d/cores
