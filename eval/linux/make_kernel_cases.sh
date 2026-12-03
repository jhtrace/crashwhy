#!/bin/bash
# Builds the test kernel and modules, boots one QEMU guest per scenario until it panics, and
# lays the dumps out as kcases/caseNN/{vmcore,vmlinux,fabnet.ko,fabplug.ko,contosoflt.ko} in a
# random order. The key (case -> scenario) goes to key/kkey.json.
#   KDIR=<configured, built kernel tree> eval/linux/make_kernel_cases.sh
set -u
repo=$(pwd)
here=$repo/examples/linux-kernel-scenarios
out=/tmp/kout
OUT=$out KDIR=$KDIR "$here/build.sh"
mkdir -p kcases key
scenarios=${SCENARIOS:-"slab-overrun stale-ring spin-deadlock mutex-deadlock orphaned-mutex nulled-session unloaded-plugin bit-flip"}
n=0
echo "{" > key/kkey.json
roles="slab-overrun:1 stale-ring:2 spin-deadlock:3 mutex-deadlock:4 orphaned-mutex:5 nulled-session:6 unloaded-plugin:7 bit-flip:8 tree-cycle:9 flush-deadlock:10 softirq-lock:11 array-overflow:12 double-put:13"
for sc in $(echo $scenarios | tr ' ' '\n' | shuf); do
  role=$(echo $roles | tr ' ' '\n' | sed -n "s/^$sc://p")
  if ! python3 "$here/capture.py" "$KDIR/arch/x86/boot/bzImage" "$out/initramfs.gz" "$role" "$out/$sc.vmcore" 240; then
    tail -40 "$out/$sc.vmcore.console.txt"; continue
  fi
  grep -E "BUG|panic|Oops|fault|lockup|blocked" "$out/$sc.vmcore.console.txt" | head -5
  n=$((n + 1))
  case=$(printf 'case%02d' $n)
  mkdir -p "kcases/$case"
  mv "$out/$sc.vmcore" "kcases/$case/vmcore"
  cp "$out/$sc.vmcore.console.txt" "key/$case.console.txt"
  ln "$KDIR/vmlinux" "kcases/$case/vmlinux" 2>/dev/null || cp "$KDIR/vmlinux" "kcases/$case/vmlinux"
  cp "$out/fabnet.ko" "$out/fabplug.ko" "$out/contosoflt.ko" "kcases/$case/"
  [ $n -gt 1 ] && sed -i '$ s/$/,/' key/kkey.json
  echo "  \"$case\": \"$sc\"" >> key/kkey.json
done
echo "}" >> key/kkey.json
cat key/kkey.json
