#!/bin/bash
# Probe 2: arvo.db schema, and a no-sanitizer rebuild that leaves a core dump.
out=$1
curl -sSfL -o /tmp/arvo.db https://github.com/n132/ARVO-Meta/releases/download/v3.0.0/arvo.db
python3 - <<'P'
import sqlite3
c=sqlite3.connect('/tmp/arvo.db')
for (n,s) in c.execute("select name,sql from sqlite_master where type='table'"):
    print(s)
    for r in c.execute(f"select * from {n} limit 2"): print([str(x)[:200] for x in r])
    print(n, c.execute(f"select count(*) from {n}").fetchone())
P
id=42487096
img=n132/arvo:$id-vul
docker pull -q $img >/dev/null
mkdir -p $out/core-$id
timeout 1800 docker run --rm --ulimit core=-1 -v $PWD/$out/core-$id:/cores $img bash -c '
  export SANITIZER=none SANITIZER_FLAGS_none= FUZZING_ENGINE=libfuzzer
  compile >/tmp/c.log 2>&1; echo compile rc=$?; tail -5 /tmp/c.log
  ldd /out/set_eval_fuzzer | head; nm /out/set_eval_fuzzer | grep -c asan
  cd /cores; ulimit -c unlimited
  echo "/cores/core.%p" > /proc/sys/kernel/core_pattern 2>/dev/null || echo "cannot set core_pattern: $(cat /proc/sys/kernel/core_pattern)"
  /out/set_eval_fuzzer -handle_segv=0 -handle_bus=0 -handle_abrt=0 -handle_ill=0 -handle_fpe=0 /tmp/poc; echo "run rc=$?"
  ls -la /cores' 2>&1 | tail -40
cat /proc/sys/kernel/core_pattern
