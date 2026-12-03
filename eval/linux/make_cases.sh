#!/bin/bash
# Builds fabd into /opt/fabd, runs every scenario there until it leaves a core, and lays the
# cores out as cases/caseNN/{core,fabd,plugin.so,libvendor.so} in a random order. The key
# (case -> scenario) goes to key/key.json, apart from the cases.
set -u
repo=$(pwd)
sudo sysctl -w kernel.core_pattern=core >/dev/null
sudo mkdir -p /opt/fabd && sudo chown "$(id -u)" /opt/fabd
EXTRA_CFLAGS="-fdebug-prefix-map=$repo/examples/linux-scenarios=/src/fabd" \
  examples/linux-scenarios/build.sh /opt/fabd
mkdir -p cases key
scenarios="heap-overrun stale-ring deadlock signal-lock unloaded-plugin bit-flip busy-wait orphaned-lock nulled-session fork-lock"
n=0
echo "{" > key/key.json
roles="heap-overrun:1 stale-ring:2 deadlock:3 signal-lock:4 unloaded-plugin:5 bit-flip:6 busy-wait:7 orphaned-lock:8 nulled-session:9 fork-lock:10"
for sc in $(echo $scenarios | tr ' ' '\n' | shuf); do
  role=$(echo $roles | tr ' ' '\n' | sed -n "s/^$sc://p")
  run=/opt/fabd/run/r$role
  mkdir -p "$run"
  (cd "$run" && ulimit -c unlimited && timeout 30 /opt/fabd/fabd --role "$role" >out.txt 2>&1)
  echo "$sc: exit $? $(head -c 120 "$run/out.txt" | tr '\n' ' ')"
  if [ ! -f "$run/core" ]; then echo "  no core for $sc"; continue; fi
  n=$((n + 1))
  case=$(printf 'case%02d' $n)
  mkdir -p "cases/$case"
  cp --sparse=always "$run/core" "cases/$case/core"
  cp /opt/fabd/fabd /opt/fabd/plugin.so /opt/fabd/libvendor.so "cases/$case/"
  [ $n -gt 1 ] && sed -i '$ s/$/,/' key/key.json
  echo "  \"$case\": \"$sc\"" >> key/key.json
done
echo "}" >> key/key.json
cat key/key.json
